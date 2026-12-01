Feature: The board reads each source through its integration
  The board's network makes every call to GitHub, SonarQube Cloud and
  OpenSSF Scorecard through one integrations Caller, as the integration
  that host is, so the call log holds it and a test replays it. These
  scenarios answer from an integrations cassette.

  Scenario Outline: A read is made as its host's integration
    Given a cassette answering GET "<url>" with 200 and {"ok": true}
    When the board's network fetches "<url>"
    Then the answer is 200 with {"ok": true}
    And the call was made as "<plugin>" "read"

    Examples:
      | url                                                  | plugin            |
      | https://api.github.com/repos/o/r                     | github.board-read |
      | https://sonarcloud.io/api/measures/component?x=1     | sonarcloud.read   |
      | https://api.securityscorecards.dev/projects/github.com/o/r | openssf.scorecard |

  Scenario: A refusal comes back as GitHub's answer
    Given a cassette answering GET "https://api.github.com/repos/o/r" with 404 and {"message": "Not Found"}
    When the board's network fetches "https://api.github.com/repos/o/r"
    Then the answer is 404 with {"message": "Not Found"}

  Scenario: A source that keeps failing comes back as its last answer
    Given a cassette answering GET "https://api.github.com/repos/o/r" with 503 and {"message": "busy"}
    When the board's network fetches "https://api.github.com/repos/o/r"
    Then the answer is 503 with {"message": "busy"}

  Scenario: A source that never answers is noted as no answer
    Given a cassette answering GET "https://api.github.com/repos/o/r" with no answer
    When the board's network fetches "https://api.github.com/repos/o/r"
    Then there is no answer, and the note starts "no answer: "

  Scenario: A URL that is not https is refused before any call
    Given a cassette answering GET "https://api.github.com/repos/o/r" with 200 and {}
    When the board's network fetches "http://api.github.com/repos/o/r"
    Then there is no answer, and the note starts "http://api.github.com/repos/o/r is not https"
    And no call was made
