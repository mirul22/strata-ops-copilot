# Discovery: Contoh Hartanah Sdn Bhd

> Portfolio simulation. Contoh Hartanah Sdn Bhd, its buildings, people and
> data are fictional. Nothing here is legal advice.

## 1. Who the client is

Contoh Hartanah Sdn Bhd is a small property management company in Selangor.
It manages three condominiums for their management corporations: Residensi
Meranti (320 units), Residensi Cempaka (210 units) and Residensi Seroja
(90 units). The office has one property manager, two admin executives and
one account assistant.

Today the office runs on Excel, WhatsApp and shared folders:

- Maintenance fees and sinking fund are tracked in one Excel file per building.
- Residents report problems by WhatsApp, phone or walk-in. Some become
  tickets in a spreadsheet, some do not.
- House rules, by-laws and AGM minutes are PDFs, several of them scanned.
- Contractors are a list in a Google Sheet with phone numbers and notes.

What the manager said at kickoff:

> "My admins spend half the week chasing late fees and answering the same
> questions. Can I renovate on Sunday? Where do I park my second car? The
> answer is in the house rules, but nobody reads them."

> "When the lift breaks, three residents WhatsApp three different people.
> I find out last."

> "I don't want a robot sending letters to residents. If anything goes out
> under our name, I want to see it first."

## 2. Who uses it

| | Property manager | Resident | Contractor |
|---|---|---|---|
| Wants | See arrears and open tickets at a glance; send correct notices fast | Quick answers about rules; report a problem and see its status; book facilities | Clear job details and who to contact |
| Frustrated by | Repeat questions, missing tickets, chasing staff for updates | Waiting days for a reply; unclear rules | Vague WhatsApp messages, no unit or access info |
| Must never | Have notices sent without review | See another resident's data, waive fees, approve actions | See resident personal data beyond what the job needs |

## 3. How they work today

**Arrears chase.** The account assistant filters the Excel ledger each
month, copies names into a Word template, prints reminder letters and
WhatsApps the worst cases. Unit numbers are typed in different formats
(A-12-3, A12-03, Blk A 12-3), so filtering misses people. About two days a
month.

**Broken lift.** Residents message whoever they know. An admin opens a row
in the ticket sheet, calls a contractor from the list, and updates the row
when they remember. The manager often hears about it from a resident first.

**"Can I renovate on Sunday?"** An admin searches the house rules PDF, or
answers from memory. Answers differ between admins, and some are out of
date because an AGM later changed the rule.

## 4. Questions I would ask

**Data**
1. Where does each type of data live today, and who updates it?
2. Which file is the source of truth for arrears when Excel and the bank disagree?
3. Are AGM minutes and by-laws available as text, or only scans?
4. When an AGM changes a rule, how is the house rules document updated?

**Users**
5. Who would use this first: admins, the manager, or residents?
6. Which three questions do residents ask most often?
7. How do residents prefer to be contacted: WhatsApp, email or letter?
8. Do contractors need access, or only receive messages from the office?

**Risk**
9. What must a person always approve before it goes out?
10. Who can see personal data like IC numbers and phone numbers today?
11. Is any resident data allowed to leave Malaysia or go to a cloud AI provider?
12. What happens today when an admin gives a wrong answer about a rule?

**Success**
13. Which task, if it took half the time, would matter most to you?
14. How will we know after 30 days that this is worth continuing?
15. What would make you switch it off?

## 5. Assumptions

Because the client is fictional, these stand in for real answers:

- The manager is the only person who approves notices, assignments and bookings.
- About 15% of ledger rows have problems: inconsistent unit ids, duplicate
  payments, missing dates or negative amounts.
- Two of the AGM minutes change a house rule, and the house rules PDF was
  not updated after one of them.
- Residents write in a mix of English and Malay.
- Resident data may go to a cloud LLM only after IC numbers and phone
  numbers are redacted.
- The first users are office staff. Resident access comes later in the pilot.
