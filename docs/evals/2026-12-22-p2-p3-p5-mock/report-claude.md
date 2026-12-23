# P2, P3 and P5 on a mock model

The mock plays the model according to the table in `scripts/evals_paths.py`. The results check the measurement tool (reading sessions, repo state and hidden tests), not the models. Only the size of the requests sent by the CLI (P5) is valid without a model.

## claude

### P2: review

| variant | bugs | hits | recall | false alarms | clean changes |
| --- | --- | --- | --- | --- | --- |
| none | 12 | 0 | 0% | 0 | 3 |
| self | 12 | 6 | 50% | 0 | 3 |
| fresh | 12 | 10 | 83% | 1 | 3 |

### P3: question before assumption, test before code

| variant | ambiguous with a question | clear with a question (excess) | test before code |
| --- | --- | --- | --- |
| bare | 1/4 | 0/4 | 1/4 |
| persona | 3/4 | 1/4 | 2/4 |
| step | 4/4 | 0/4 | 4/4 |

### P5: fresh session with a handoff file

| variant | hidden tests | requests per task | peak request (characters) |
| --- | --- | --- | --- |
| A | 4/6 | 3.0 | 55790 |
| B | 6/6 | 6.0 | 55684 |

## Agreement with the expected result

- ✓ p2/claude: hits and false alarms match the mock table
- ✓ p3/claude: questions and the test → code order match the mock table
- ✓ p5/claude: hidden tests match the mock table
