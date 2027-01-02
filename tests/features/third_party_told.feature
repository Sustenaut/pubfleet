Feature: The nightly says what the package reports found
  reports.sh finds the third-party run on each pull request the night told of, and
  `pubfleet third-party told` reads its report. The job that wrote the report had opened
  archives made by others, so the report is only counted, and a name is passed on only
  when it looks like one.

  Background:
    Given the night told of "o/a" and its pull request #7

  Rule: What a report says is counted, and names are passed on only when they look like names

    Scenario: A report's versions, those to look at and those not read
      Given #7 brings a report of:
        | ecosystem | name         | version | what   |
        | npm       | @babel/core  | 7.30.0  | look   |
        | pypi      | requests     | 2.33.0  | new    |
        | crates    | serde_json   | 1.0.200 | unread |
      When the reports are gathered
      Then the line for #7 has the versions:
        | is                      | look  | unread |
        | npm:@babel/core 7.30.0  | true  | false  |
        | pypi:requests 2.33.0    | false | false  |
        | crates:serde_json 1.0.200 | false | true |

    Scenario Outline: A version whose <part> is no <part> is counted without its name
      Given #7 brings a report of:
        | ecosystem   | name   | version   | what |
        | <ecosystem> | <name> | <version> | look |
      When the reports are gathered
      Then the line for #7 counts 1 new version and 1 to look at, and names none

      Examples:
        | part      | ecosystem | name                         | version           |
        | name      | npm       | <https://evil.example\|here> | 1.0.0             |
        | name      | npm       | a *b*                        | 1.0.0             |
        | version   | npm       | left-pad                     | 1.0.0 <!channel>  |
        | version   | npm       | left-pad                     | 1.0.0\n<!channel> |
        | name      | npm       | left-pad\n                   | 1.0.0             |
        | name      | npm       | 200 letters                  | 1.0.0             |
        | name      | npm       | no text                      | 1.0.0             |
        | ecosystem | gems      | rails                        | 8.0.0             |

  Rule: A pull request without a finished report is named, and nothing fails

    Scenario: No version was new
      Given #7 brought nothing new, so its run has no report
      When the reports are gathered
      Then nothing is written for #7

    Scenario: A repository without the report is passed over
      Given the repository has no third-party workflow
      When the reports are gathered
      Then nothing is written for #7

    Scenario: A night that told of no pull request asks GitHub nothing
      Given the night told of no pull request
      And GitHub does not answer for the workflows
      When the reports are gathered
      Then nothing is written for #7

    Scenario Outline: A third-party run that <what> is "<why>"
      Given the third-party run on #7 <what>
      When the reports are gathered
      Then the line for #7 says "<why>", with <run>

      Examples:
        | what                               | why       | run     |
        | is not there yet                   | pending   | no run  |
        | has not ended                      | pending   | its run |
        | failed                             | failed    | its run |
        | was cancelled                      | failed    | its run |
        | failed, and its jobs can't be read | failed    | its run |
        | got no machine                     | unstarted | its run |

    Scenario Outline: A report that <what> is unreadable
      Given the report on #7 <what>
      When the reports are gathered
      Then the line for #7 says "unreadable", with its run

      Examples:
        | what                         |
        | is no zip                    |
        | holds no JSON                |
        | holds a list                 |
        | holds versions of no shape   |
        | is longer than is read       |
        | is too big to download       |
        | could not be downloaded      |

    Scenario Outline: When GitHub does not answer for <what>, the message can say so
      Given GitHub does not answer for <what>
      When the reports are gathered
      Then the line for #7 says "unreadable", with <run>

      Examples:
        | what             | run     |
        | the workflows    | no run  |
        | the pull request | no run  |
        | its runs         | no run  |
        | its artifacts    | its run |

    Scenario: The command says what it needs
      When told is run without the pull request
      Then it stops with "the following arguments are required: --repo, --pr, --run"

    Scenario: The other commands still need a place to write
      When read is run without --output
      Then it stops with "the following arguments are required: -o/--output"
