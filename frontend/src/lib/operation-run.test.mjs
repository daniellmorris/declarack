import test from "node:test";
import assert from "node:assert/strict";
import { awaitOperationRun } from "./operation-run.mjs";
test("run watcher retries reads only and returns the completed server result", async () => {
  let calls = 0;
  const statuses = [];
  const result = await awaitOperationRun("id", {
    delay: async () => {},
    onUpdate: (run) => statuses.push(run.status),
    api: async (path, method) => {
      assert.equal(path, "v1/runs/id");
      assert.equal(method, "GET");
      if (++calls === 1) throw new Error("transient");
      return calls === 2
        ? { status: "running" }
        : { status: "completed", result: { container_id: "new" } };
    },
  });
  assert.deepEqual(result, { container_id: "new", run_id: "id" });
  assert.deepEqual(statuses, ["running", "completed"]);
});
test("interrupted and failed runs expose their record instead of retrying execution", async () => {
  for (const status of ["failed", "interrupted"])
    await assert.rejects(
      awaitOperationRun("id", {
        api: async () => ({ status, error: "inspect before retry" }),
        delay: async () => {
          throw Error("must not retry");
        },
      }),
      (error) =>
        error.details.run_id === "id" &&
        error.message === "inspect before retry",
    );
});
