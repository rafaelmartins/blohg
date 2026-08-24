.. _deploy:

Deploying your blog
===================

Using Docker
------------

blohg also ships a ``Dockerfile`` that runs it behind gunicorn_, reading
the blog straight from a bind-mounted Git repository. See :ref:`docker`
for the full walkthrough.

.. _gunicorn: https://gunicorn.org/


Using a WSGI app
----------------

At this point you should have a Git repository with your blog ready to be
deployed.

Copy it to your remote server as usual. e.g. by pushing to a bare repository::

    $ git remote add production ssh://user@yourdomain.tld/path/to/my_blohg.git
    $ git push production master

Supposing that your Git repository is ``my_blohg``.

The blohg deployment process is similar to any other Flask_-powered application.
Take a look at the Flask_ deployment documentation:

.. _Flask: http://flask.pocoo.org/

http://flask.pocoo.org/docs/deploying/

To create your Flask_ ``app`` object, use the following code:

.. code-block:: python

   from blohg import create_app
   application = create_app('/path/to/my_blohg')

There's a sample ``blohg.wsgi`` file (for Apache_ mod_wsgi_) available here:

.. _Apache: http://httpd.apache.org/
.. _mod_wsgi: http://www.modwsgi.org/

https://github.com/rafaelmartins/blohg/blob/master/share/blohg.wsgi

Using static pages
------------------

.. program:: blohg freeze

You can use the `freeze` command to generate a static version of your
blog. This will create a :file:`build` directory with the content of
your blog as static pages. This way, you can put those pages (via
:command:`ftp`, :command:`rsync`, :command:`git`, ...) on a static
hosting provider.

.. option:: --serve

   This option will serve your generated pages as a local web
   server. This can be used to check that all links works fine, or
   that all content has been generated.

.. option:: --noindex

   This option will generate your post as html files rather than as
   directories containing a :file:`index.html` file.

.. note::

   This command uses `Frozen-Flask`_ as underlying generator. The
   configuration parameters from Frozen-Flask are also efective for
   this command, just put them inside blohg's :ref:`configuration file
   <configuration>`. One worth mentionning is ``FREEZER_BASE_URL``, as
   it indicates which base url to put in front of the external links,
   like is used for all the attachments.

.. _`Frozen-Flask`: http://packages.python.org/Frozen-Flask/
