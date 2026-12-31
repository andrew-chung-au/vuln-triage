# Drill defect

`notify_no_fix.patch` is the planted defect for the on-call drill (US-15, #315). It is the reverse of the responder's own fix in PR #265. It puts back the check in `backend/vulntriage/mail/message.py` that makes the owner notification fail for a finding with no fixed version, while `VT_DEMO_DEFECT=notify_no_fix` is set. The backend refuses that setting outside `dev` and `test`.

`main` never carries the defect. It is applied only to a copy:

- **The Compose stub loop.** `make test-compose JOB=responder`, which runs in the `responder` workflow (start it with `make responder-ci BRANCH=<branch>`; the workflow is kept disabled between runs). `ci/test-compose.sh` copies `backend/` to `.scratch/drill-backend/`, applies the patch there, and builds the stack's backend image from that copy (`VT_DRILL_BACKEND_CONTEXT` in `compose.responder.yaml`). Your working tree is not changed.
- **A drill with the real agent:** see #314.

`tests/test_drill_patch.py` (`make test`) checks two things:
- the patch still applies to the current `message.py`;
- with the patch applied, a no-fixed-version finding fails to format only while the setting is on.

If `message.py` changes so that the patch no longer applies, that test fails. Regenerate the patch against the new code. It must still restore the same check.
