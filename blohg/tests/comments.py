# -*- coding: utf-8 -*-
"""
    blohg.tests.comments
    ~~~~~~~~~~~~~~~~~~~~

    Module with tests for the comment systems integration (Disqus and Isso).

    :copyright: (c) 2010-2013 by Rafael Goncalves Martins
    :license: GPL-2, see LICENSE for more details.
"""

import codecs
import os
import unittest

from pygit2 import Repository, Signature
from shutil import rmtree
from tempfile import mkdtemp

from blohg import create_app
from blohg.vcs_backends.git import GitRepository
from blohg.vcs import REVISION_WORKING_DIR


class CommentsTestCase(unittest.TestCase):

    def setUp(self):
        self.repo_path = mkdtemp()
        GitRepository.create_repo(self.repo_path)
        # files must be in the index (FileCtx reads working-dir files
        # through it) and HEAD must exist for the working-dir change ctx
        repo = Repository(self.repo_path)
        repo.index.add_all()
        repo.index.write()
        sign = Signature('foo', 'foo@example.com')
        tree = repo.index.write_tree()
        repo.create_commit('refs/heads/master', sign, sign, 'foo', tree, [])
        self.app = create_app(repo_path=self.repo_path,
                              revision_id=REVISION_WORKING_DIR)

    def tearDown(self):
        try:
            rmtree(self.repo_path)
        except:
            pass

    def _write_config(self, extra_lines):
        config = os.path.join(self.repo_path, 'config.yaml')
        with codecs.open(config, 'a', encoding='utf-8') as fp:
            fp.write(extra_lines)

    def _get_post(self):
        client = self.app.test_client()
        rv = client.get('/post/lorem-ipsum/')
        self.assertEqual(rv.status_code, 200)
        return rv.data

    def test_default_no_comments(self):
        # default repo_template config: no COMMENTS, no DISQUS
        data = self._get_post()
        self.assertFalse(b'disqus_thread' in data)
        self.assertFalse(b'isso-thread' in data)
        self.assertFalse(b'#disqus_thread' in data)
        self.assertFalse(b'#isso-thread' in data)

    def test_disqus_explicit(self):
        self._write_config('\nCOMMENTS: disqus\nDISQUS: foobar\n')
        data = self._get_post()
        self.assertTrue(b'disqus_thread' in data)
        self.assertTrue(b'foobar.disqus.com/embed.js' in data)
        self.assertTrue(b'#disqus_thread' in data)
        self.assertFalse(b'isso-thread' in data)
        self.assertFalse(b'embed.min.js' in data)

    def test_disqus_backward_compatible(self):
        # old config: only DISQUS set, no COMMENTS key
        self._write_config('\nDISQUS: foobar\n')
        data = self._get_post()
        self.assertTrue(b'disqus_thread' in data)
        self.assertTrue(b'foobar.disqus.com/embed.js' in data)
        self.assertFalse(b'isso-thread' in data)

    def test_isso(self):
        self._write_config('\nCOMMENTS: isso\n')
        data = self._get_post()
        self.assertTrue(b'id="isso-thread"' in data)
        self.assertTrue(b'data-isso-id="post/lorem-ipsum"' in data)
        self.assertTrue(b'data-isso="/isso/"' in data)
        self.assertTrue(b'/isso/js/embed.min.js' in data)
        self.assertTrue(b'#isso-thread' in data)
        self.assertFalse(b'disqus_thread' in data)

    def test_isso_custom_url(self):
        self._write_config('\nCOMMENTS: isso\n'
                           'ISSO_URL: https://comments.example.com/isso\n')
        data = self._get_post()
        # trailing slash is normalized
        self.assertTrue(b'data-isso="https://comments.example.com/isso/"'
                        in data)
        self.assertTrue(
            b'https://comments.example.com/isso/js/embed.min.js' in data)

    def test_comments_none(self):
        self._write_config('\nCOMMENTS: none\nDISQUS: foobar\n')
        data = self._get_post()
        self.assertFalse(b'disqus_thread' in data)
        self.assertFalse(b'isso-thread' in data)

    def test_comments_invalid_value(self):
        self._write_config('\nCOMMENTS: bogus\nDISQUS: foobar\n')
        data = self._get_post()
        self.assertFalse(b'disqus_thread' in data)
        self.assertFalse(b'isso-thread' in data)

    def test_no_comments_on_pages(self):
        # comment embeds only show on posts, not plain pages
        self._write_config('\nCOMMENTS: isso\nDISQUS: foobar\n')
        client = self.app.test_client()
        rv = client.get('/about/')
        self.assertEqual(rv.status_code, 200)
        self.assertFalse(b'disqus_thread' in rv.data)
        self.assertFalse(b'id="isso-thread"' in rv.data)
        self.assertFalse(b'embed.min.js' in rv.data)
