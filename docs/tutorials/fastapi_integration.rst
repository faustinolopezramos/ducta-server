FastAPI integration
===================

Build your own small API on ducta-server's classes: start pipelines, and check their
status, over HTTP. Use it when the built-in :doc:`REST API </server_api>` is more than you
need, or when you want different routes.

For most cases the built-in API is enough: it already starts runs, streams logs and
checks permissions.

Before you start
----------------

.. code-block:: bash

   pip install ducta-server       # brings FastAPI, uvicorn and Ducta
   ducta init project --name my_project

The code
--------

Save this as ``api_demo.py``, next to ``my_project/``:

.. code-block:: python

   from pathlib import Path

   from fastapi import FastAPI, HTTPException
   from ducta import PipelineExecutor

   from ducta_server.server.execution.manager import ExecutionManager
   from ducta_server.server.execution.runner import RunSpec
   from ducta_server.server.models.execution import ExecuteRequest
   from ducta_server.server.workspace.manager import WorkspaceManager

   app = FastAPI(title="Custom Ducta API")

   # One manager for the whole app: it holds the runs and their queue.
   EXEC_MANAGER = ExecutionManager()
   PROJECT_ROOT = Path("./my_project").resolve()


   @app.post("/run/{pipeline_name}")
   async def run_pipeline(pipeline_name: str, body: ExecuteRequest):
       """Start a pipeline run and return at once."""
       workspace = WorkspaceManager(PROJECT_ROOT)
       executor = PipelineExecutor(workspace.load_context(body.env))
       if not executor.validate_pipeline(pipeline_name):
           raise HTTPException(status_code=404, detail=f"Pipeline {pipeline_name} not found")

       # Runs in the background on the server's event loop.
       execution = EXEC_MANAGER.execute(
           RunSpec(
               source_path=PROJECT_ROOT,
               pipeline_name=pipeline_name,
               env=body.env,
               start_date=body.start_date,
               end_date=body.end_date,
           )
       )
       return {"execution_id": execution.id, "status": execution.status}


   @app.get("/status/{execution_id}")
   async def get_status(execution_id: str):
       """The state of one run."""
       try:
           return EXEC_MANAGER.get_execution(execution_id)
       except Exception:
           raise HTTPException(status_code=404, detail="Execution not found")

``ExecutionManager.execute`` must be called from the event loop, which is why the route is
``async``.

Run it
------

.. code-block:: bash

   uvicorn api_demo:app --reload

.. code-block:: bash

   curl -X POST "http://localhost:8000/run/etl" \
        -H "Content-Type: application/json" \
        -d '{"env": "dev"}'

   curl "http://localhost:8000/status/<execution_id>"

Before you use it for real
--------------------------

This example has no authentication and keeps history in memory.

- **Authentication:** add OAuth2 or JWT to the routes.
- **History:** set ``DATABASE_URL`` (SQLite or PostgreSQL) to keep runs across restarts.
- **Logs:** stream them from the ``ExecutionManager`` over a WebSocket.

See also
--------

- :doc:`REST API </server_api>`: the built-in routes, settings and permissions.
- :doc:`Running ducta-server </server>`: running the full server for a team.
