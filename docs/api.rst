API reference
=============

Client
------

.. autoclass:: pxweb.PxWebClient
   :members:
   :show-inheritance:
   :exclude-members: distribution, project_url, default_base_url,
      default_timeout, rate_limit, default_rate, throttle_key, retry_policy,
      logger, error_class, key_env, key_params, key_header, key_required,
      missing_key_message, response_encoding, default_cache_ttl,
      force_user_agent, announce_each_attempt, default_connect_timeout

.. autofunction:: pxweb.list_presets

Presets
-------

.. autoclass:: pxweb.Preset
   :members:

.. autofunction:: pxweb.get_preset

.. autodata:: pxweb.presets.PRESETS
   :no-value:

.. autodata:: pxweb.presets.ALIASES
   :no-value:

Metadata and selections
-----------------------

.. autoclass:: pxweb.TableMeta
   :members:

.. autoclass:: pxweb.Variable
   :members:

.. automodule:: pxweb.selection
   :members: expand, resolve, cells, chunk, parse_selection

JSON-stat 2.0
-------------

.. autofunction:: pxweb.parse_jsonstat2

.. autofunction:: pxweb.to_tidy

.. autofunction:: pxweb.to_wide

.. autofunction:: pxweb.period_date

Exceptions
----------

.. autoexception:: pxweb.PxWebError
   :show-inheritance:

.. autoexception:: pxweb.PxWebHTTPError
   :show-inheritance:

.. autoexception:: pxweb.BotChallengeError
   :show-inheritance:

Command line
------------

.. autofunction:: pxweb.cli.main

.. autofunction:: pxweb.cli.cli
