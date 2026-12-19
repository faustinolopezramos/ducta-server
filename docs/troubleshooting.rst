Troubleshooting
===============

Find what you see in the left column. If it is not here, the message on screen usually
names the setting or the permission involved; :doc:`Running ducta-server </server>` explains
each setting.

Installing and starting
-----------------------

.. list-table::
   :header-rows: 1

   * - What you see
     - Why, and what to do
   * - ``ducta-server: command not found``
     - The environment you installed it in is not active. Activate it (``source ducta-env/bin/activate``)
   * - ``Ducta, the pipeline engine ducta-server runs on, is not installed``
     - Install the engine: ``pip install 'ducta~=0.4.0'``, or its wheel until 0.4 is on PyPI (:ref:`Installation <installation-from-source-before-the-pypi-release>`)
   * - ``… runs on Ducta 0.4.x, and Ducta … is installed``
     - Another version of Ducta is installed. Install a 0.4 release, as above
   * - ``Refusing to serve on … without authentication``
     - You started it on an address other than this computer's (``--host``). Turn accounts on first (:ref:`Accounts <server-accounts>`), or bind to ``127.0.0.1``
   * - The server starts and warns that ``JWT_SECRET_KEY is the default`` or that ``DUCTA_ADMIN_PASSWORD is unset or 'admin'``
     - Accounts are on with public defaults: anyone could sign in as admin. Set both (:ref:`Settings <server-settings>`)
   * - The browser cannot reach the address
     - Check that the server is still running and the port (``--port``, default ``8000``). ``/health`` answers ``{"status":"ok", …}`` when it is up
   * - A pipeline fails because Java or Spark is missing
     - Install Java 17 or 21 and ``ducta[spark]``, or set ``settings.engine: pandas`` in the project's ``ducta.yaml`` (local files only)

Choosing a model
----------------

.. list-table::
   :header-rows: 1

   * - What you see
     - Why, and what to do
   * - Build or Ask says it needs a model
     - Choose one in **AI › Settings**, or with ``ducta-server setup`` (:ref:`Installation <installation-choose-an-ai-model>`). With accounts on, an admin does it
   * - ``ducta-server doctor`` says the model does not answer
     - A local model: check that its server (Ollama, LM Studio…) is running and has the model. A remote one: run ``ducta-server login`` again
   * - Drafts are slow, or come back "sent back 3 times"
     - The model is too small. A code model of about 7B parameters or more works (:ref:`Choosing a local model <choosing-a-local-model>`)
   * - A project refuses AI features
     - Its ``ducta.yaml`` turns them off, or allows only a local model (the ``server.ai`` block, :doc:`AI </ai>`)

In the web app
--------------

.. list-table::
   :header-rows: 1

   * - What you see
     - Why, and what to do
   * - "This project has no data the agents can read yet"
     - Add a source in **Data › Sources**
   * - **Try with real data** says the examples do not say how to compute the result
     - Check that each expected row follows from the rows above it, and that they use your data's words. If they do, approve: the model writes the steps
   * - A step "was sent back 3 times"
     - The model could not write it. Press **Let the agents continue** to try again, start over with a more specific request, or choose a larger model
   * - "No dataset … in this project" under a proposed step
     - That step reads what an earlier one writes, and nothing has run yet. It goes away after the run
   * - Ask answers "Not defined yet"
     - No approved metric covers the question. Define it in **Data › Metrics** and have it approved
   * - You cannot approve your own metric
     - Someone else with the ``operator`` or ``admin`` role has to
   * - A dataset is missing when you publish a data product, or is refused
     - Only results with a certified run can be published. Approve the last step in **Build**
   * - A button is greyed out
     - Your role does not allow it: hover over it to see which permission it needs
   * - You uploaded a newer file and nothing changed
     - An upload is a copy. The new file is another dataset; pipelines still read the first one
   * - Code and Git are not in the menu
     - Turn on **Engineering**, at the bottom of the menu
   * - A run stays queued
     - Others are ahead of it, or an earlier run of the same pipeline has not finished. See **Runs**

When a run fails
----------------

Open it in **Runs › History**. The page says what failed, where, and what changed since the
last run that worked. **Explain with AI** puts the error in plain words, and **Fix with**
**AI** drafts a correction for you to review. :ref:`A tour of the web app <web_app-when-a-run-fails>`
has the details.

Still stuck
-----------

- Run ``ducta-server doctor`` and ``ducta-server --version``, and note the version shown in
  **Settings › About**.
- Open an issue on `GitHub <https://github.com/faustinolopezramos/ducta-server/issues>`__ with
  what you did, what you expected, and the message you saw. Leave out passwords, keys and
  data.
- A security problem goes to the private channel in :doc:`Security </security>`, not to an
  issue.
