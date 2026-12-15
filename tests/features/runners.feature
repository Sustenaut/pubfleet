Feature: pubfleet runners keeps where an owner's private repositories run their CI to a state file
  The state's ci block names the runner label the private repositories' jobs take, among the
  labels it may name, and the owner's billing page. pubrules' workflows read the organization
  variable CI_RUNS_ON when a run starts; --check prints how it differs and fails, --apply sets
  it, visible to private repositories only. Both say what the private repositories' Actions
  cost this month, beside the billing page. GitHub's answers about an organization's variables
  and billing are written by hand: the test org can't be recorded for them yet.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Scenario Outline: A ci block that names no allowed runner is refused before GitHub is asked: <why>
    Given the state's ci block is '<block>'
    When I run "pubfleet runners --check"
    Then it fails
    And stderr mentions "<says>"

    Examples:
      | why                      | block                                                                                                                  | says                                                      |
      | an unlisted runner       | {"version": 1, "private-runner": "my-runner", "runners": ["my-runners", "ubuntu-latest"], "billing": "https://github.com/organizations/o/settings/billing"} | private-runner must be one of its runners                 |
      | a label that isn't one   | {"version": 1, "private-runner": "my runners", "runners": ["my runners"], "billing": "https://github.com/organizations/o/settings/billing"}                 | runners must list the runner labels                       |
      | another owner's billing  | {"version": 1, "private-runner": "my-runners", "runners": ["my-runners"], "billing": "https://github.com/organizations/x/settings/billing"}                 | billing must be the owner's billing page                  |
      | an unknown setting       | {"version": 1, "private-runner": "my-runners", "runners": ["my-runners"], "billing": "https://github.com/organizations/o/settings/billing", "budget": 5}    | budget is not a setting                                   |

  Scenario: --check shows how CI_RUNS_ON differs and what the private repositories' Actions cost, and sets nothing
    Given the state's ci block is '{"version": 1, "private-runner": "ubuntu-latest", "runners": ["my-runners", "ubuntu-latest"], "billing": "https://github.com/organizations/o/settings/billing", "included-compute-usd": 18}'
    When I run "pubfleet runners --check --month 2026-12"
    Then it fails
    And it prints "o: CI_RUNS_ON differs from the state"
    And it prints "  - my-runners (visibility private)"
    And it prints "  + ubuntu-latest (visibility private)"
    And it prints "o: private repositories' Actions in 2026-12: $1.50 of $18.00 included, $0.00 billed"
    And it prints "  billing: https://github.com/organizations/o/settings/billing"

  Scenario: --apply creates CI_RUNS_ON for private repositories, and an unreadable report fails nothing
    Given the state's ci block is '{"version": 1, "private-runner": "ubuntu-latest", "runners": ["my-runners", "ubuntu-latest"], "billing": "https://github.com/organizations/o/settings/billing"}'
    When I run "pubfleet runners --apply --month 2026-12"
    Then it succeeds
    And it prints "  not set; the state has ubuntu-latest, for private repositories"
    And it prints "  set      CI_RUNS_ON"
    And it prints "o: this month's Actions use can't be read"

  Scenario: CI_RUNS_ON as the state says passes
    Given the state's ci block is '{"version": 1, "private-runner": "my-runners", "runners": ["my-runners", "ubuntu-latest"], "billing": "https://github.com/organizations/o/settings/billing"}'
    When I run "pubfleet runners --check --month 2026-12"
    Then it succeeds
    And it prints "o: CI_RUNS_ON is my-runners, for private repositories, as the state says"
    And it prints "o: private repositories' Actions in 2026-12: $1.50, $0.00 billed"
