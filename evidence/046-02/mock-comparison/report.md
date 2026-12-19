# Test Lab: Memory comparison

State: COMPLETE
Fixture SHA-256: `a8d482be65349460ce418e5dccb0567dd96a131e45086af9edad571755cb5549`
Device/model: mock / mock:fixture
Profile: context 4096, output 640, temperature 0.65, thinking False, speed fast

| Arm | Correspondence | Available decisions | Sent | Replies read | First contact decision | Refusals | Qualified | Journals | Moves |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Memory off | home_terminal | 0 | 0 | 0 | None | 0 | 1 | 0 | 0 |
| Memory on | home_terminal | 0 | 0 | 0 | None | 0 | 1 | 0 | 0 |

| Arm | Journal limit/hour | Used | Blocked journal offers | Durable | Distinct passages | Environment interactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Memory off | Unlimited | 0 | 0 | 1 | 0 | 0 |
| Memory on | Unlimited | 0 | 0 | 1 | 0 | 0 |

Mock inference is a functional fixture, not evidence of autonomous behavior.
