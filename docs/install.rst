.. _install:

Installing blohg
================

This section will guide you through the alternatives for setting up blohg in
your operating system. blohg is currently tested on Linux_ and Windows_,
but should works in any operating system where Flask_ and Git_ run properly.

blohg works on Python >= 3.10.

blohg is available at the *Python Package Index* (PyPI_):

http://pypi.python.org/pypi/blohg

.. _Linux: http://kernel.org/
.. _Windows: http://windows.microsoft.com/
.. _Flask: http://flask.pocoo.org/
.. _Git: http://git-scm.com/
.. _PyPI: http://pypi.python.org/

.. warning::

   libgit2 is experimental and breaks the ABI every minor release. You may have
   some trouble when trying to get pygit2 working.


Manually
--------

Download the latest tarball from PyPI_, extract it and run::

    # pip install .


Using ``pip``
-------------

To install blohg using ``pip``, type::

    # pip install blohg

This installs a recent version of libgit2_ as part of pygit2's own
dependencies (yeah, packaging tools don't always handle non-python
dependencies smoothly; see the official documentation for instructions about
how to install it on your operating system if it doesn't come with a
prebuilt wheel for your platform).

.. _libgit2: http://libgit2.github.com/

You should be careful about the version of libgit2 installed on your system.
The major and minor versions of pygit2 should match the major and minor versions
of libgit2, e.g. if the required version of pygit2 is 0.19.1, you need
libgit2-0.19.*.


Gentoo Linux
------------

There's a Gentoo_ ebuild available in the main tree. Install it using::

    # emerge -av www-apps/blohg

.. _Gentoo: http://www.gentoo.org/
