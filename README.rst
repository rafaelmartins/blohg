blohg
~~~~~

blohg is a simple and easy to use blog engine, that uses Git as backend, to
store the content of the posts and pages.

blohg doesn't have a nice control panel nor WYSIWIG editors. All the
content is written using any text editor and reStructuredText with some
custom directives.


- Home Page: http://blohg.org/
- Documentation: http://docs.blohg.org/
- Source code: https://github.com/rafaelmartins/blohg


Requirements
============

- Python >= 3.10
- Git
- libgit2 (installed automatically as a pygit2 dependency; see
  `docs/install.rst`_ if there's no prebuilt wheel for your platform)


Installation
============

.. warning::

   The version published on PyPI is not the latest. Install from source
   (Git) to get current fixes and the Git-only engine described in this
   README.

From PyPI::

    $ pip install blohg

From source::

    $ git clone https://github.com/thermcampos/blohg.git
    $ cd blohg
    $ pip install .

Either way, this installs the ``blohg`` command.


Quick start
===========

Create a new blog repository::

    $ blohg initrepo --repo-path my_blohg
    $ cd my_blohg
    $ git add .
    $ git commit -m 'initial commit'

Run the development server::

    $ blohg runserver

Generate a static version of the blog::

    $ blohg freeze

Or run it with Docker::

    $ docker build -t ghcr.io/thermcampos/blohg:latest .
    $ docker run -d -p 8000:8000 -v /path/to/my_blohg:/repo:ro ghcr.io/thermcampos/blohg:latest

See `docs/new-blog.rst`_, `docs/write.rst`_, `docs/deploy.rst`_ and
`docs/docker.rst`_ for more details.

.. _docs/install.rst: docs/install.rst
.. _docs/new-blog.rst: docs/new-blog.rst
.. _docs/write.rst: docs/write.rst
.. _docs/deploy.rst: docs/deploy.rst
.. _docs/docker.rst: docs/docker.rst
