.. upgrade:

Upgrading blohg
===============

Enabling Isso comments (0.14+)
------------------------------

blohg 0.14 adds Isso_ (self-hosted comments) as an alternative to Disqus,
selected via the ``COMMENTS`` configuration option (``disqus``, ``isso`` or
``none``). The engine is backward compatible: configurations that only set
``DISQUS`` keep working and default to Disqus. If you don't want Isso,
no changes are needed.

**Configuration** (``config.yaml``)::

    # Disqus (existing behavior; the COMMENTS key is optional)
    COMMENTS: disqus
    DISQUS: your-disqus-id

    # Isso
    COMMENTS: isso
    ISSO_URL: /isso/            # or https://comments.example.com/

    # Disable comments entirely
    COMMENTS: none

**Template changes** are only needed if you want Isso (or if your repository
overrides the default templates). The built-in ``_posts.html`` already knows
how to render both systems; your repository templates just need to declare
where the Isso blocks are rendered:

1. In ``templates/base.html``, add an ``isso_header`` block right after the
   existing ``disqus_header`` block::

       <!-- begin isso header -->
       {% block isso_header %}{% endblock %}
       <!-- end isso header -->

2. In ``templates/posts.html``, add an ``isso_post`` block right after the
   existing ``disqus_post`` block::

       <!-- start isso post -->
       {% block isso_post %}{% endblock %}
       <!-- end isso post -->

3. Still in ``templates/posts.html``, update the "Comments" permalink
   anchor. Replace::

       {% if is_post(post.slug) and config.DISQUS -%}
       <a href="{{ url_for('views.content', slug=post.slug) }}#disqus_thread">Comments</a> -
       {%- endif %}

   with::

       {% if is_post(post.slug) and comment_system != 'none' -%}
       <a href="{{ url_for('views.content', slug=post.slug) }}#{% if comment_system == 'isso' %}isso-thread{% else %}disqus_thread{% endif %}">Comments</a> -
       {%- endif %}

If your repository overrides ``_posts.html``, copy the new
``isso_header``/``isso_post`` blocks from the built-in template into your
override. Note that the Disqus blocks now render only when
``comment_system == 'disqus'`` (previously they checked only
``config.DISQUS``); apply the same condition change to your Disqus blocks
if you keep a custom ``_posts.html``.

The blog only embeds Isso's client script; the Isso server itself must be
deployed and configured separately (moderation, notifications, etc. live on
the Isso side). With ``ISSO_URL: /isso/``, your web server must reverse
proxy ``/isso/`` to the Isso server; a full URL like
``https://comments.example.com/`` also works. See the Isso quickstart_ and
`server installation`_ docs.

.. _Isso: https://isso-comments.de/
.. _quickstart: https://isso-comments.de/docs/guides/quickstart/
.. _`server installation`: https://isso-comments.de/docs/reference/installation/


From <=0.12
-----------

blohg 0.13 drops Mercurial support entirely. Git is now the only supported
VCS backend, and blohg requires Python >= 3.10.

If your blog repository is stored in Mercurial, convert it to Git before
upgrading (e.g. using ``git-remote-hg`` or ``hg-git``) and update your
deployment/WSGI scripts to point at the converted Git repository. The
``.. include-hg::`` reStructuredText directive still works unchanged, since
it was already VCS-agnostic under the hood.

See ``MIGRATION.md`` in the source distribution for the full list of
underlying dependency and API changes.


From <=0.5.1
------------

blohg 0.6 introduces support to Flask 0.7, that comes with some backwards
incompatibilities.

You'll need to run the flask-07-upgrade.py_ script inside your blog
repository to fix your templates, as described in the Flask documentation:

.. _flask-07-upgrade.py: https://raw.github.com/mitsuhiko/flask/master/scripts/flask-07-upgrade.py

http://flask.pocoo.org/docs/upgrading/#version-0-7


From <=0.9.2
------------

blohg 0.10 introduces Facebook_/`Google+`_ integration using the
`Open Graph`_ protocol.

.. _Facebook: http://www.facebook.com/
.. _`Google+`: http://plus.google.com/
.. _`Open Graph`: http://ogp.me/

See :ref:`posts_html`, or just add the following content to your ``base.html``
template, inside of the ``<head>`` and ``</head>`` tags:

.. sourcecode:: html+jinja

    <!-- begin opengraph header -->
    {% block opengraph_header %}{% endblock %}
    <!-- end opengraph header -->

blohg 0.10 uses ``jinja2.Markup`` to return HTML content from the models,
deprecating the usage of the ``safe`` filter. You may want to fix your templates:

.. sourcecode:: diff

    --- a/templates/posts.html
    +++ b/templates/posts.html
    @@ -21,9 +21,9 @@
    
     <!-- begin html parsed by docutils -->
     {% if full_content -%}
    -    {{ post.full_html|safe }}
    +    {{ post.full_html }}
     {% else -%}
    -    {{ post.abstract_html|safe }}
    +    {{ post.abstract_html }}
     {%- endif %}
     <!-- end html parsed by docutils -->
    
The directive ``.. include::`` was patched and will just have access to files
from the Mercurial repository for now. This change improves the security,
avoiding the access of files from the host filesystem, and makes it possible to
include files inside the repository. Please remove any calls of this directive
that were using files outside the repository.

