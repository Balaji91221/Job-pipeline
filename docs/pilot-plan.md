# RoleTrail pilot plan

Run one private workflow on the existing Python app and SQLite database. Find an eligible opening, review a résumé, apply manually, and record the outcome.

## Verified baseline

On handoff commit `f8c3306`, the dashboard opened with SQLite. The CSV replay added 1,298 company records and 29 historical opening records. A second import added zero. The focused Python checks reported 263 passed and two skipped, and all 17 browser-assistant tests passed. The full Python run ended without a result.

A simulated US-only posting reached the personal alert sender. The five live board checks also failed in the cloud because the proxy returned HTTP 403 for Greenhouse, Ashby, and Lever. No real message or application was sent during verification.

## Execution order

| Step | Work | Pass condition |
| --- | --- | --- |
| 1. Fix personal alert eligibility | Add a regression for “Remote, US residents only.” Reuse the current eligibility rules when queueing an alert and before dispatch. | The US-only posting remains in All jobs and produces zero personal alerts. An eligible India posting produces one simulated alert across repeat scans. |
| 2. Verify one live feed | Start with one Greenhouse employer board. Use a host that can reach its public API and run the monitor in preview. | Two complete checks succeed, the monitor records the last successful check, and a captured role leads to the employer’s posting. A failed check retains the previous snapshot. |
| 3. Complete one manual application | Choose one real eligible opening. Review a role-specific résumé using the applicant’s own experience, submit on the employer site, and log the actual submission. | After restart, the tracker shows one application with the exact résumé, submission date, channel, and follow-up. |
| 4. Verify one alert channel | After the previous gates pass, send one owner-approved Telegram test alert and verify receipt. Simulate retries and restart before enabling ongoing alerts. | The intended recipient gets the test message. Repeat scans and simulated retries produce no duplicate alerts. |

The pilot uses one owner, one board, and one alert channel. Additional boards, social intake, automated application email, hosted deployment, and multi-user access can be evaluated after the pilot passes.

See the [engineering handoff](../ENGINEERING.md) for the full specification and the [resource index](../resources/README.md) for the offline replay.
