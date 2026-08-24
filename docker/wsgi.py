# -*- coding: utf-8 -*-
"""
    docker.wsgi
    ~~~~~~~~~~~

    WSGI entrypoint used by the Docker image. Points blohg at the Git
    repository mounted into the container (REPO_PATH, default /repo).

    :copyright: (c) 2010-2013 by Rafael Goncalves Martins
    :license: GPL-2, see LICENSE for more details.
"""

import os

import pygit2

from blohg import create_app

# The repo is bind-mounted from the host, so its owning UID will rarely
# match the container's runtime user; skip libgit2's ownership check.
pygit2.option(pygit2.GIT_OPT_SET_OWNER_VALIDATION, 0)

application = create_app(os.environ.get('REPO_PATH', '/repo'))
