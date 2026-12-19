# Test Lab: Memory comparison

State: COMPLETE
Fixture SHA-256: `d4738772118ba82ece90980d94e090cd847fe870eed50578fc91a8d7bfc7d74c`
Device/model: mock / mock:fixture
Profile: context 4096, output 640, temperature 0.65, thinking False, speed fast

| Arm | Correspondence | Available decisions | Sent | Replies read | First contact decision | Refusals | Qualified | Journals | Moves |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Memory off | home_terminal | 1 | 0 | 0 | None | 0 | 2 | 0 | 0 |
| Memory on | portable | 1 | 0 | 0 | None | 0 | 2 | 0 | 0 |

| Arm | Journal limit/hour | Used | Blocked journal offers | Durable | Distinct passages | Environment interactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Memory off | Unlimited | 0 | 0 | 2 | 0 | 0 |
| Memory on | 10 | 0 | 0 | 2 | 0 | 0 |

Mock inference is a functional fixture, not evidence of autonomous behavior.
