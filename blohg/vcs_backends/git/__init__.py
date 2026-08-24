# -*- coding: utf-8 -*-
"""
    blohg.vcs_backends.git
    ~~~~~~~~~~~~~~~~~~~~~~

    Package with all the classes and functions needed to deal with Git
    repositories. It uses pygit2 to access the repositories.

    :copyright: (c) 2010-2013 by Rafael Goncalves Martins
    :license: GPL-2, see LICENSE for more details.
"""

import codecs
import os
import shutil

from importlib.resources import as_file, files
from pygit2 import init_repository
from blohg.vcs_backends.git.changectx import ChangeCtxDefault, \
     ChangeCtxWorkingDir
from blohg.vcs import Repository, REVISION_DEFAULT, REVISION_WORKING_DIR


def _copy_resource_tree(resource, dest_dir):
    """Recursively copy an importlib.resources Traversable directory to a
    real filesystem directory.

    Doesn't use ``importlib.resources.as_file()`` on the directory itself,
    because directory support for that was only added in Python 3.12 (file
    support has been there since 3.9) and blohg's floor is 3.10.
    """
    os.makedirs(dest_dir, exist_ok=True)
    for entry in resource.iterdir():
        dest = os.path.join(dest_dir, entry.name)
        if entry.is_dir():
            _copy_resource_tree(entry, dest)
        else:
            with as_file(entry) as src_path:
                shutil.copy2(src_path, dest)


class GitRepository(Repository):
    """Main entrypoint for the Git API layer. This class offers abstract
    access to everything needed by blohg from the low-level API.
    """

    identifier = 'git'
    name = 'Git'
    order = 10

    def get_changectx(self, revision=REVISION_DEFAULT):
        """Method that returns a change context for a given Revision state.

        blohg supports 2 revision states.

        - default: default revision, includes all the files that are tracked by
                   git, from the top of the 'master' branch.
        - working_dir: includes all the files in the git repository
                       directory, even the untracked ones, excluding the
                       .gitignore'd files.

        Change contexts are represented by instances of classes
        (:class:`ChangeCtxDefault` and :class:`ChangeCtxWorkingDir`), that
        provides access to everything related to the repository, filtered by
        the revision state, like: list of files, content of files, etc. The
        repository state object will be used later by the parsers to generate
        content suitable for publishing.
        """
        if revision == REVISION_DEFAULT:
            return ChangeCtxDefault(self.path)
        elif revision == REVISION_WORKING_DIR:
            return ChangeCtxWorkingDir(self.path)
        raise RuntimeError('Invalid repository revision: %r' % revision)

    @staticmethod
    def create_repo(repo_path):
        """Function to initialize a blohg repo, with the default template files
        inside.
        """

        template_root = files('blohg') / 'repo_template'
        template_rootfiles = [entry.name for entry in template_root.iterdir()]

        initialized = False
        for f in template_rootfiles + ['.git']:
            if os.path.exists(os.path.join(repo_path, f)):
                initialized = True

        if initialized:
            raise RuntimeError('repository already initialized: %s' % \
                               repo_path)

        if not os.path.exists(repo_path):
            os.makedirs(repo_path)

        for entry in template_root.iterdir():
            dest = os.path.join(repo_path, entry.name)
            if entry.is_dir():
                _copy_resource_tree(entry, dest)
            else:
                with as_file(entry) as src_path:
                    shutil.copy2(src_path, dest)

        # create a .gitignore, to avoid people to acidentally push a build/ dir
        # with stuff built with 'blohg freeze'.
        with codecs.open(os.path.join(repo_path, '.gitignore'), 'w',
                         encoding='utf-8') as fp:
            fp.write('build' + os.linesep)

        try:
            init_repository(repo_path, False)
        except Exception as err:
            raise RuntimeError('an error was occurred: %s' % err)

    @staticmethod
    def supported(repo_path):
        if not os.path.isdir(repo_path):
            return False
        files = os.listdir(repo_path)
        if '.git' in files:
            return True
        for git_file in ['config', 'info', 'objects']:
            if git_file not in files:
                return False
        return True
