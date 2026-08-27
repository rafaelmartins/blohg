.. _docker:

Running blohg with Docker
==========================

blohg ships a ``Dockerfile`` that packages the app and serves it with
gunicorn_. The image doesn't bundle a blog: it expects a blohg Git
repository (created with :program:`blohg initrepo`, see
:ref:`new-blog`) to be bind-mounted into the container at ``/repo``.

.. _gunicorn: https://gunicorn.org/


Building the image
-------------------

From the root of the ``blohg`` source tree::

    $ docker build -t ghcr.io/thermcampos/blohg:latest .


Running a container
---------------------

Point the container at your blog's repository (the same directory you'd
pass as ``--repo-path`` to :program:`blohg runserver`)::

    $ docker run -d \
        --name blohg \
        -p 8000:8000 \
        -v /path/to/my_blohg:/repo:ro \
        ghcr.io/thermcampos/blohg:latest

The blog is then reachable at ``http://localhost:8000/``.

The repository is read-only from the container's point of view (``:ro``),
which matches how blohg reads content: everything comes from the
``master`` branch tip via libgit2/pygit2, not from files sitting in a
working directory. Push new commits to that repository (e.g. with
``git push``) and blohg picks up the new revision on the next request.

.. note::

   Bind-mounted repositories are almost always owned by a different UID
   than the container's runtime user. blohg's Docker entrypoint disables
   libgit2's repository ownership check (``GIT_OPT_SET_OWNER_VALIDATION``)
   to account for this -- only mount repositories you trust.


Running blohg CLI commands
----------------------------

The ``blohg`` CLI (:program:`blohg initrepo`, :program:`blohg freeze`,
:program:`blohg runserver`, ...) is installed in the image, on ``PATH``.
Override the default command to run it instead of serving::

    # initrepo into a mounted, empty dir
    $ docker run --rm --user "$(id -u):$(id -g)" \
        -v /path/to/my_blohg:/repo -w /repo \
        ghcr.io/thermcampos/blohg:latest blohg initrepo --repo-path /repo

    # freeze to static files
    $ docker run --rm --user "$(id -u):$(id -g)" \
        -v /path/to/my_blohg:/repo -w /repo \
        ghcr.io/thermcampos/blohg:latest blohg freeze --repo-path /repo

    # dev server, with live reload
    $ docker run --rm -p 5000:5000 -v /path/to/my_blohg:/repo \
        ghcr.io/rmcampos/blohg:latest blohg runserver --repo-path /repo --host 0.0.0.0

.. note::

   The image runs as a non-root ``blohg`` user by default. Commands that
   write into the mounted repository (``initrepo``, ``freeze``) need
   ``--user "$(id -u):$(id -g)"`` so the container writes as your host
   user, or they'll fail with ``Permission denied``. Read-only commands
   (``runserver`` against an already-committed repo) don't need it.

   The ownership-check bypass described above only applies to the
   gunicorn serving path (``docker/wsgi.py``); plain CLI commands go
   through libgit2's normal ownership check, so mount repositories owned
   by the UID you run the container as.


Configuration
---------------

.. option:: REPO_PATH

   Path, inside the container, to the blohg Git repository. Defaults to
   ``/repo``. Only useful if you mount the repository somewhere else.

.. option:: PORT

   Port gunicorn binds to inside the container. Defaults to ``8000``.

Everything else (title, tagline, theme, extensions, ...) is configured the
usual way, in the repository's ``config.yaml``.


docker-compose
----------------

A minimal ``docker-compose.yml`` is included as well::

    services:
      blohg:
        image: ghcr.io/thermcampos/blohg:latest
        build: .
        ports:
          - "8000:8000"
        volumes:
          - ./my_blohg:/repo:ro
        environment:
          REPO_PATH: /repo
        restart: unless-stopped

Run it with::

    $ docker compose up -d


Publishing the image
-----------------------

To push a build to GitHub Container Registry, under the ``ghcr.io/thermcampos/blohg`` repository::

    $ docker build -t ghcr.io/thermcampos/blohg:latest .
    $ docker login
    $ docker push ghcr.io/thermcampos/blohg:latest

Tag with a version instead of (or in addition to) ``latest`` for
reproducible deploys::

    $ docker build -t ghcr.io/thermcampos/blohg:0.14-rc1 -t ghcr.io/thermcampos/blohg:latest .
    $ docker push ghcr.io/thermcampos/blohg:0.14-rc1
    $ docker push ghcr.io/thermcampos/blohg:latest
