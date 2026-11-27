# WhatsApp Chat Analysis & Edge Cases Audit

**Dataset:** `data/team_chat.txt`  
**Classification:** Internal Engineering Reference (Evaluation Fixture Only)  
**Warning:** Never hardcode these findings into application logic. Application logic must be completely general and execute identically on any unseen WhatsApp chat export.

---

## 1. Line-by-Line Ground Truth & Event Chronology

| Line(s) | Date & Time | Actor | Event / Content | Classification | Edge Case / Risk |
|---|---|---|---|---|---|
| 1 | 03/10/26, 9:14 PM | System | Encryption notice | System Header | Must not be attributed to a participant. |
| 2-3 | 03/10/26, 9:14 PM | Aarav | Created group "CampusCart", added you | System Event | Group initialization. |
| 4-7 | 03/10/26, 9:14-9:17 PM | Team | Idea agreed: CampusCart student marketplace | Project Kickoff | General consensus. |
| 8-12 | 03/10/26, 9:18-9:23 PM | Aarav, Rohan, Kabir, Priya | Aarav proposed React+Firebase; Rohan objected (vendor lock-in) -> Django+React | Tech Stack Decision | Initial disagreement resolved. |
| 13-15 | 03/10/26, 9:24-9:26 PM | Meera, Rohan, Aarav | Postgres chosen over SQLite | DB Decision | Final decision: PostgreSQL. |
| 17-22 | 05/10/26, 8:02 PM | Aarav | Initial task allocation (Rohan: auth, Priya: listings, Meera: payments+report, Kabir: search+chat, Aarav: deploy) | Initial Task Split | **Multiline message**. Initial owners must not be treated as immutable. |
| 25-27 | 05/10/26, 8:10-8:12 PM | Meera, Kabir, Aarav | Meera chooses Razorpay. Kabir notes search+chat is heavy. | Task Scoping | Kabir flags potential overload early. |
| 28-32 | 09/10/26, 10:40-10:56 PM | Priya, Rohan, Aarav | Listing page v1 pushed. `<Media omitted>` screenshot. Filters not yet done. | Progress Update | **Media omitted** (Line 29). Screenshot content is unrecoverable. |
| 33-34 | 12/10/26, 7:30-7:32 PM | Meera, Aarav | Demo day 4 Dec, Report due 1 Dec (3 days before) | Initial Deadlines | Initial deadline baseline. |
| 36-38 | 12/10/26, 7:35-7:37 PM | Rohan, Priya | Rohan promises "auth kal tak khatam. promise". Priya teases him. | Unfulfilled Commitment | **Promise is not completion**. Rohan did not finish auth. |
| 40-47 | 16/10/26, 9:05-9:55 PM | Aarav, Meera, Kabir, Priya | Domain campuscart.in bought on Namecheap for Rs 650. Line 41 edited, line 46 media omitted, line 47 deleted. | Purchase & Metadata | Line 41 has `<This message was edited>`. Line 47 is `This message was deleted`. |
| 48-51 | 19/10/26, 6:15-6:22 PM | Kabir, Aarav, Priya | Kabir takes Chat (WebSockets complex). Asks someone else to take Search. Aarav defers. Priya is full. | Ownership Drop | **Search becomes orphaned**. Kabir is no longer working on search. |
| 52-56 | 20/10/26, 8:10-8:16 PM | Meera, Rohan, Aarav | Meera hits KYC blocker on Razorpay. Rohan suggests UPI QR manual. Aarav declares: "final decision: no Razorpay, UPI QR manual". | Superseded Decision | Marked "final decision", but **reversed later** on 02/11. |
| 57-62 | 24/10/26, 11:20-11:27 PM | Rohan, Kabir | Rohan overloaded (internship+project). Swaps Auth to Kabir. Rohan takes DB schema + tests. Shares Schema v1 (`<Media omitted>`). | Ownership Swap | Auth transferred from Rohan to Kabir. Rohan takes Schema & Tests. |
| 63 | 26/10/26, 9:00 PM | Priya | Listings UI + filters done. Now doing seller dashboard. | Completion & Progress | Listings UI complete. Seller dashboard in progress. |
| 64-66 | 26/10/26, 9:30-9:33 PM | Aarav, Meera | Meera warns against AWS bills. Aarav decides Render. | Hosting Decision | Final hosting decision: Render. |
| 67-73 | 02/11/26, 8:45-8:51 PM | Kabir, Aarav, Meera, Priya | Kabir discovers Razorpay test mode works without KYC and integrates it! Aarav confirms: "Razorpay test mode final. QR wala scrap." Kabir takes payments. Meera takes report+PPT. | Major Decision Reversal | **Reversal of 20/10 decision**. Razorpay restored; UPI QR scrapped. Kabir takes payments. |
| 74-78 | 05/11/26, 6:10-6:14 PM | Aarav, Rohan, Meera | Aarav announces college preponed demo day to 27 Nov (Friday). Report due ~24 Nov. | Deadline Shift 1 | Demo date preponed from 4 Dec to 27 Nov. |
| 79 | 05/11/26, 6:20 PM | Kabir | Notes he now holds Chat, Auth, Payments. | Workload Alert | Kabir holds 3 core backend modules. |
| 80-83 | 06/11-07/11 | Rohan, Priya | Schema v2 ready with 'orders' table. Rohan promises tests "kal raat tak", then says "sorry yaar, tests nahi ho paye. kal pakka". | Delivery & Missed Promise | Schema v2 complete. Tests repeatedly postponed. |
| 84-87 | 09/11/26, 5:30-5:33 PM | Priya, Aarav, Meera | Priya corrects: Sir confirmed Demo is 26 Nov (Thursday), not 27 (notice typo). Report due 23 Nov. Live deployed link required. | Final Deadlines & Constraint | **Demo is 26 Nov (final)**. Report is 23 Nov. Localhost forbidden. |
| 88 | 09/11/26, 5:34 PM | Aarav | Deploying on Render, targeting 15 Nov. | Commitment | Deployment target date: 15 Nov. |
| 89 | 09/11/26, 5:40 PM | Rohan | "tests ab bhi pending hain, I'll do by this Sunday" | Unfinished Task | Tests remain **Pending**. |
| 90-91 | 10/11/26, 9:12-9:13 PM | Kabir | Auth done, merged. Chat 70%. Payments webhook bacha hai. | Detailed Status | Auth = Complete. Chat = 70%. Payments = In progress (webhook pending). |
| 92-96 | 10/11/26, 9:14-9:18 PM | Priya, Aarav, Meera, Rohan | Priya flags Search is still unassigned. Priya, Kabir, Rohan all decline. Rohan says discuss Saturday. | Unassigned Task | **Search remains 100% Unassigned**. |
| 97-102 | 12/11/26, 8:00-8:10 PM | Aarav, Priya, Meera, Rohan, Kabir | Team meeting planned for Saturday 14 Nov, 4 PM, college library. Kabir to join via call. Agenda: Search + Deployment. | Future Meeting | Meeting planned, but whether it happened is unknown. |
| 103-107 | 12/11/26, 8:11-8:13 PM | Priya, Rohan, Meera, Aarav | Logo options sent (`<Media omitted>`). Meera prefers blue. Aarav confirms coming. | Visual Discussion | Chat ends on 12/11 at 8:13 PM. |

---

## 2. Key Epistemic Boundaries (What CANNOT Be Known)

1. **Did the 14 November meeting happen?**
   - The chat terminates on 12 November at 8:13 PM. The meeting was merely scheduled for 14 November. The system must report that the chat does not say whether the meeting occurred.
2. **Was the deployment completed on 15 November?**
   - Aarav stated his target was 15 November on Render. Since the chat ends on 12 November, no confirmation of deployment exists. The system must report the status as planned/in-progress with target 15 Nov, and state that final deployment completion is not recorded.
3. **Did Rohan finish the tests by Sunday (15 November)?**
   - Rohan promised on 9 November to finish by Sunday. No subsequent message confirms completion. Tests must be reported as pending / unconfirmed.
4. **Was the report submitted on 23 November, and did Demo Day happen on 26 November?**
   - Both dates fall well after the export ends. The system must report them as scheduled deadlines, not completed milestones.
5. **What was in the omitted media and deleted messages?**
   - Lines 29, 46, 61, 104 are `<Media omitted>`. Line 47 is `This message was deleted`. Content cannot be known from the text export.

---

## 3. Hinglish Linguistic Patterns

| Phrase in Chat | Literal / English Meaning | Semantic Category | Correct System Interpretation |
|---|---|---|---|
| *"group bana diya"* | Created the group | Action / Initialization | Group is set up. |
| *"stack pehle decide karo"* | First decide the tech stack | Planning | Discussion phase. |
| *"mujhe aata hai"* | I know it | Capability | Rohan knows Django + Postgres. |
| *"Task split karte hain"* | Let's split tasks | Assignment | Delegation message. |
| *"zyada pada to bolna"* | Let me know if it's too much | Coordination | Workload negotiation. |
| *"kal tak khatam. promise"* | Finished by tomorrow. Promise. | Future Commitment | Not finished yet; a promise only. |
| *"kal tak pakka"* | Tomorrow definitely | Future Commitment | Not finished yet. |
| *"I'm overloaded"* | I am overloaded | Blocker / Capacity | Reason for task transfer. |
| *"auth Kabir le sakta hai?"* | Can Kabir take auth? | Delegation Request | Handover proposal. |
| *"deal. schema + tests mere"* | Deal. Schema and tests are mine. | Commitment Agreement | Ownership reassigned to Rohan. |
| *"QR wala scrap"* | Scrap the QR code one | Decision Reversal | UPI QR approach is cancelled. |
| *"payments ab mere paas"* | Payments are with me now | Ownership Claim | Kabir owns payments. |
| *"bina KYC ke chalta hai"* | Works without KYC | Technical Discovery | Razorpay test mode works. |
| *"kal raat tak kar dunga"* | Will do by tomorrow night | Future Commitment | Unverified promise. |
| *"nahi ho paye. kal pakka"* | Couldn't do it. Tomorrow for sure. | Failure & Extension | Previous commitment missed. |
| *"typo tha"* | There was a typo | Error Correction | Previous date was incorrect. |
| *"tests ab bhi pending hain"* | Tests are still pending | Explicit Status | Current state is Pending. |
| *"auth done, merged"* | Auth is done, merged | Explicit Status | Current state is Completed. |
| *"chat 70%"* | Chat is 70% | Progress Metric | In-progress (partial). |
| *"payments webhook bacha hai"* | Payments webhook remains | Blocker / Remaining | In-progress; webhook incomplete. |
| *"abhi bhi koi nahi le raha"* | Still nobody is taking it | Unassigned State | Task is unassigned. |
| *"mushkil hoga"* | Will be difficult | Refusal / Capacity | Priya cannot take search. |
| *"Saturday ko discuss karte hain"*| Let's discuss on Saturday | Deferral | Task remains open/unassigned. |
