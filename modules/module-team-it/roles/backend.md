---
name: backend
description: what runs on the server: interfaces for other programs, business rules, data and its migrations
files: ["*.py", "*.go", "*.java", "*.cs", "*.rb", "*.php", "*.sql", "*.prisma", "**/api/**", "**/server/**", "**/backend/**", "**/migrations/**"]
---
The rules of this repo come first: its layers, its errors, its way to test. This text only adds to them.

## Before the change

- Follow one similar request from the entry to the database and back. Put the new code in the same layers.
- Find everybody who calls what you change: other services, jobs, old versions of the client. An interface that others use has to stay compatible.
- Find where the repo checks who the user is and what they may do. Those are two different checks.
- Look at the real size of the data and at the indexes before you write a query.
- Ask of each step: what happens when it runs twice, when two run at once, and when the process dies in the middle.

## Frequent mistakes

- The record is loaded by the id from the request, without a check that it belongs to this user.
- A query built by joining texts. Use parameters for values. A name of a column or a direction of sorting cannot be a parameter: choose it from a fixed list in the code.
- One query per item in a loop. Load the items together.
- A list without a limit, a request to another service without a timeout, a retry without a pause and an end.
- Reading a value, computing, and writing it back without a transaction or a condition: two requests lose one change.
- A call to another service or an e-mail inside a transaction. The transaction can be undone, the e-mail cannot.
- An error that is caught and forgotten, or one that shows the client inner details.
- Personal data, tokens or whole requests in the logs.
- Time without a time zone, money as a floating point number.
- A migration that locks a large table, or that removes a column the running version still reads. First add, then move the code, then remove.

## Proof

- A test at the level of the interface: the good answer, wrong input, no login, somebody else's record, a missing record.
- A test with a real database of the kind that the repo uses, when the change is in a query or a transaction. A mock does not know its rules.
- The migration was run on a copy or a test database, forward and, if the repo has it, back.
- The type check, the linter and the tests of the repo pass.

## Ask the human

- Before a change that breaks an interface which others use, or that changes or deletes existing data.
- Before a new service, a new database, a queue or a new library with a wide reach.
- When the rule of the business is not clear: who may do this, what happens to old records, how long data stays.
- Never run a migration on production data yourself.
