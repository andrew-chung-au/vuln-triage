# Drill defect

`notify_no_fix.patch` is the planted defect for the on-call drill (US-15, #315). It is the reverse of the responder's own fix in PR #265. It puts back the check in `backend/vulntriage/mail/message.py` that makes the owner notification fail for a finding with no fixed version, while `VT_DEMO_DEFECT=notify_no_fix` is set. The backend refuses that setting outside `dev` and `test`.

`main` never carries the defect. It is applied only to a copy:

- **The Compose stub loop.** `make test-compose JOB=responder`, which runs in the `responder` workflow (start it with `make responder-ci BRANCH=<branch>`; the workflow is kept disabled between runs). `ci/test-compose.sh` copies `backend/` to `.scratch/drill-backend/`, applies the patch there, and builds the stack's backend image from that copy (`VT_DRILL_BACKEND_CONTEXT` in `compose.responder.yaml`). Your working tree is not changed.
- **A drill with the real agent.** `make drill-plant NAME=<name>` (`plant.sh`) creates a throwaway `drill/<name>` branch from `main`. It applies this patch and `notify_no_fix-tests.patch`, which puts back the tests PR #265 changed so they assert the planted failure again, and removes `tests/test_drill_patch.py` and `tests/test_drill_plant.py`, which check `main`'s state. The responder works against that branch with `RESPONDER_BASE_BRANCH=drill/<name>`. Steps: [docs/responder.md, "Run the drill again"](../../docs/responder.md#run-the-drill-again) (#314).

`tests/test_drill_patch.py` (`make test`) checks three things:
- the patch still applies to the current `message.py`;
- with the patch applied, a no-fixed-version finding fails to format only while the setting is on;
- `notify_no_fix-tests.patch` still applies to the current tests.

`tests/test_drill_plant.py` runs `plant.sh` in a throwaway repository.

If `message.py` or those tests change so that a patch no longer applies, the test fails. Regenerate the patch against the new code; it must still restore the same check and the same tests.
