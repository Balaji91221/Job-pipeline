# Application tracker

For local use, start the app with `python jf.py serve` and open [the tracker](http://127.0.0.1:8765/tracker). Keep it on the loopback interface. The local single-user app has no login. The hosted workspace uses its existing owner sign-in. The SQLite database and exported files contain private job search records and may contain your résumé.

## Use a discovered or external opening

1. From a discovered posting, choose **Track**. Depending on the source, confirm **Track this job** or **Open or create tracking record**. This reuses the existing record if you already tracked that posting. It makes no model call. Tailoring the job also creates a prepared record.
2. To track a role you found on another platform, choose **Add job** and paste its direct posting link. New entries stay in the unsent count.
3. After submitting on the employer's portal, open the record and choose **Record my submission**. Enter the submission time, channel and optional confirmation code. Enter a confirmation code only, without recruiter addresses or message bodies.
4. Confirm that the current prepared PDF is exactly what you used, choose the actual PDF to upload, or select **No copy available**. A snapshot in the private workspace and a SHA-256 fingerprint preserve the selected bytes when the source file changes. The snapshot size limit is 10 MiB. Files prepared outside the configured output folder must be selected explicitly. Older application records display an unknown submission date or unavailable PDF when evidence is missing.
5. Schedule the next follow-up. After you follow up, mark the action complete with its channel. Record a human reply only after receiving one. Update the stage as the application progresses. Closing the application clears pending reminders.

## Review the pipeline

Use **Applications** to switch between **Table** and **Board**. The tabs show workspace totals for all records, prepared jobs, submissions, first replies and due follow-ups. Search by company or role and choose a stage, then press **Filter**. Each page shows up to 30 matching records. Board lane counts refer to the current page.

In **Table**, click a column heading to sort or reverse the order. **Choose columns** remembers optional columns on this browser. Click the company or role to inspect the record. The résumé link downloads the recorded PDF, when present. The portal link opens the posting.

In **Board**, use the arrow controls to reach later stages. Drag a submitted card to a stage or focus its **Move** button and press Enter. Review the destination and choose **Confirm move**. Moving to Offer, Rejected, Ghosted or Withdrawn clears an outstanding follow-up. A draft opens its submission form when dragged. A drag alone never records a submission. A submitted record cannot move back to Prepared. Press Escape to dismiss a dialog.

## Save a private copy of answers

1. Open **Save submitted answers (optional)** while recording the submission or later on a record with a submission date. Choose **Add a field** to enter a question and the exact answer you gave. **Choose from profile** offers current Autofill contact fields one at a time. Verify each value against the submitted form. The current profile may have changed.
2. Include only information you want to keep. Omit passwords, access tokens, identification numbers, bank details, health information and demographic answers. Validation rejects several common sensitive fields but cannot recognize every secret in free text. The limit is 40 fields and 64 KiB per application.
3. Check the consent box and choose **Record my submission** or **Save answers**. If validation fails while recording a submission, the new transaction rolls back, including the PDF. Correct the fields or remove them and clear the box to record the submission alone.
4. **Show answers** retrieves the private copy on demand. **Hide answers** clears the displayed values. Use **Remove copy** and confirm to delete the answers from the workspace. This keeps the receipt, résumé, stage and history. To correct an answer, remove the copy and save the corrected set. The activity log records the save or removal and excludes the question and answer text.

The tracker does not read employer form contents automatically. The saved answers are owner-only, encrypted separately from the rest of the application record and excluded from CSV and Excel. Windows uses the signed-in user's DPAPI protection. Hosted storage uses the existing `JF_CREDENTIALS_KEY`. On local macOS or Linux, the key is `application-answers.key` in the checkout-specific, owner-only RoleTrail connector directory. Keep the key separate from the database when backing up. Changing the account, checkout path or key can prevent decryption. Deleting a copy does not erase previous backups.

## Outreach before applying

Open a tracked job and select **Log a message you already sent** to record a recruiter email, LinkedIn request, referral request or hiring manager email. You can set a follow-up date before applying. This does not count as an application. For standalone company conversations and templates, use [Outreach and referrals](http://127.0.0.1:8765/outreach).

## Export or audit

**Download Excel** exports Applications and Activity. If the research inbox holds imported openings, the workbook opens on **Review queue** with clickable links, screening notes and editable decisions. Changes made in Excel stay in that file. See [Connections](connections.md) to mirror tracked applications to Notion. When the company outreach log exists, Outreach and Outreach history are separate worksheets. The application sheet contains the application ID, company, role, posting URL, dates, channel, outcome, confirmation reference, local résumé filename, SHA-256 and follow-up date. **Download CSV** exports only application rows in UTF-8 for use with Excel, Sheets or Notion. Download a submitted PDF from its local tracker record.

A saved job or a prepared PDF is counted as sent only when a submission is recorded. Earlier CLI records with an outcome beyond prepared are treated as sent even if the timestamp was never entered. Dashboard times are stored in UTC, while follow-up dates use the calendar of the machine running the app. This view never sends emails, connections or applications. No external account, SMTP settings or model key are needed.
