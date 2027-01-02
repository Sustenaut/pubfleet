Feature: pubfleet variables keeps repositories' GitHub variables to a state file
  A repository's pubrules.json declares the names of the variables it reads; the owner's
  state file gives their values, strings or JSON. `check` prints how GitHub differs and
  fails; `set` sets what differs and runs the repository's deploy workflow once.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Scenario: Variables GitHub holds as the state gives them pass, however their JSON is spaced
    Given the state gives "one" the variables "{"SOME_MAP": {"a": "x", "b": "y"}, "SOME_URL": "https://example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_MAP\", \"SOME_URL\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}, "variables": {"SOME_MAP": "{ \"b\": \"y\",  \"a\": \"x\" }", "SOME_URL": "https://example.com"}}
      """
    When I run "pubfleet variables check"
    Then it succeeds
    And it prints "o/one: 2 variables as the state says"

  Scenario: --check shows the JSON entry that changed, and sets nothing
    Given the state gives "one" the variables "{"SOME_MAP": {"a": "x", "b": "z"}, "SOME_URL": "https://example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_MAP\", \"SOME_URL\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}, "variables": {"SOME_MAP": "{\"a\":\"x\",\"b\":\"y\"}", "SOME_URL": "https://example.com"}}
      """
    When I run "pubfleet variables check"
    Then it fails
    And it prints "o/one: 1 of 2 variables differ from the state"
    And it prints "-  "b": "y""
    And it prints "+  "b": "z""
    And it does not print ""a": "x""
    And the "github" integration wrote nothing

  Scenario: --apply sets only what differs, compact, and runs the deploy workflow once
    Given the state gives "one" the variables "{"SOME_MAP": {"b": "z", "a": "x"}, "SOME_URL": "https://new.example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_MAP\", \"SOME_URL\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}, "variables": {"SOME_MAP": "{\"a\":\"x\",\"b\":\"y\"}", "SOME_URL": "https://example.com"}}
      """
    When I run "pubfleet variables set --yes"
    Then it succeeds
    And the GitHub repository "o/one" is now:
      """
      {"variables": {"SOME_MAP": "{\"b\":\"z\",\"a\":\"x\"}", "SOME_URL": "https://new.example.com"}}
      """
    And the "github" integration was asked "POST repos/o/one/actions/workflows/deploy.yml/dispatches" once with:
      """
      {"ref": "main"}
      """

  Scenario: --apply a second time sets nothing and runs no deploy
    Given the state gives "one" the variables "{"SOME_MAP": {"b": "z", "a": "x"}, "SOME_URL": "https://new.example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_MAP\", \"SOME_URL\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}, "variables": {"SOME_MAP": "{\"a\":\"x\",\"b\":\"y\"}", "SOME_URL": "https://example.com"}}
      """
    When I run "pubfleet variables set --yes"
    And I run "pubfleet variables set --yes" again
    Then it succeeds
    And it prints "o/one: 2 variables as the state says"
    And the second run wrote nothing to "github"

  Scenario: --apply with nothing to change sets and runs nothing
    Given the state gives "one" the variables "{"SOME_URL": "https://example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_URL\", \"SOME_MAP\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}, "variables": {"SOME_URL": "https://example.com"}}
      """
    When I run "pubfleet variables set --yes"
    Then it succeeds
    And the "github" integration wrote nothing

  Scenario: A variable GitHub doesn't hold yet is set
    Given the state gives "one" the variables "{"SOME_URL": "https://example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_URL\", \"SOME_MAP\"]}}\n"}}
      """
    When I run "pubfleet variables check"
    Then it fails
    And it prints "SOME_URL is not set; the state has:"
    When I run "pubfleet variables set --yes"
    Then it succeeds
    And the GitHub repository "o/one" is now:
      """
      {"variables": {"SOME_URL": "https://example.com"}}
      """

  Scenario: A variable its pubrules.json doesn't declare is never set
    Given the state gives "one" the variables "{"OTHER": "x"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_URL\", \"SOME_MAP\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}}
      """
    When I run "pubfleet variables set --yes"
    Then the exit code is 1
    And it prints "o/one: its pubrules.json doesn't declare OTHER"
    And the "github" integration wrote nothing

  Scenario: A repository the state gives no variables is left alone, unless named
    Given the state gives "one" the variables "{"SOME_URL": "https://example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_URL\", \"SOME_MAP\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}, "variables": {"SOME_URL": "https://example.com"}}
      """
    When I run "pubfleet variables check"
    Then it succeeds
    And it does not print "o/two"
    When I run "pubfleet variables check two"
    Then the exit code is 2
    And stderr mentions "the state gives two no variables"

  Scenario: A repository named in another owner is refused
    Given the state gives "one" the variables "{"SOME_URL": "https://example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_URL\", \"SOME_MAP\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}}
      """
    When I run "pubfleet variables check other-org/one"
    Then the exit code is 2
    And stderr mentions "other-org/one is not one of o's"

  Scenario: Variables that can't be read fail, and say so
    Given the state gives "one" the variables "{"SOME_URL": "https://example.com"}"
    And the "github" integration answers "GET repos/o/one/actions/variables*" with 403 and:
      """
      {"message": "Resource not accessible by integration"}
      """
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_URL\", \"SOME_MAP\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}}
      """
    When I run "pubfleet variables check"
    Then the exit code is 69
    And it prints "o/one: its variables can't be read"
    And stderr mentions "pubfleet: not everything could be compared with the state"

  Scenario: variables needs to be told which
    When I run "pubfleet variables"
    Then the exit code is 2

  Scenario: The state check passes variables the repository declares
    Given the state gives "one" the variables "{"SOME_URL": "https://example.com", "SOME_MAP": {"a": 1}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_URL\", \"SOME_MAP\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state check"
    Then it succeeds

  Scenario: The state check refuses a variable the repository doesn't declare
    Given the state gives "one" the variables "{"SOME_URL": "https://example.com", "OTHER": "x"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"names\": [\"SOME_URL\", \"SOME_MAP\"], \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state check"
    Then it fails
    And it prints "o/one: its pubrules.json doesn't declare OTHER, which the state gives it"

  Scenario: The state check refuses variables for a repository that declares none
    Given the state gives "one" the variables "{"SOME_URL": "https://example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\"}\n"}}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state check"
    Then it fails
    And it prints "o/one has variables in the state, but its pubrules.json declares no variables"

  Scenario Outline: Variables of the wrong shape are refused, without asking GitHub
    Given the state gives "one" the variables "<variables>"
    When I run "pubfleet state check"
    Then it fails
    And it prints "<message>"

    Examples:
      | variables                 | message                                  |
      | []                        | its variables must be an object          |
      | {"lower": "x"}            | "lower" is not a variable's name         |
      | {"GITHUB_TOKEN": "x"}     | "GITHUB_TOKEN" is not a variable's name  |
      | {"SOME": ""}              | SOME has no value                        |
      | {"SOME": null}            | SOME has no value                        |

  Scenario: A state value equal to the default is satisfied unset, and said as information only
    Given the state gives "one" the variables "{"SOME_SECONDS": "120"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"version\": 2, \"names\": [\"SOME_SECONDS\", \"SOME_URL\"], \"defaults\": {\"SOME_SECONDS\": \"120\"}, \"deploy\": \"deploy.yml\"}}\n", ".github/workflows/deploy.yml": "on: workflow_dispatch\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo deploy\n"}}
      """
    When I run "pubfleet variables set --yes"
    Then it succeeds
    And it prints "o/one: the state gives SOME_SECONDS its default, which leaving it unset gives too (information only)"
    And it prints "o/one: 1 variables as the state says"
    And the "github" integration wrote nothing

  Scenario: An unset variable is satisfied by its default
    Given the state gives "one" the variables "{"SOME_SECONDS": 120}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"version\": 2, \"names\": [\"SOME_SECONDS\", \"SOME_URL\"], \"defaults\": {\"SOME_SECONDS\": \"120\"}}}\n"}}
      """
    When I run "pubfleet variables check"
    Then it succeeds
    And it prints "the state gives SOME_SECONDS its default"

  Scenario: A JSON default compares as the state's values do, however spaced
    Given the state gives "one" the variables "{"SOME_MAP": {"b": "y", "a": "x"}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"version\": 2, \"names\": [\"SOME_MAP\", \"SOME_URL\"], \"defaults\": {\"SOME_MAP\": {\"a\": \"x\", \"b\": \"y\"}}}}\n"}}
      """
    When I run "pubfleet variables check"
    Then it succeeds
    And it prints "the state gives SOME_MAP its default"

  Scenario: GitHub holding another value than the default the state gives is set to it
    Given the state gives "one" the variables "{"SOME_SECONDS": "120"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"version\": 2, \"names\": [\"SOME_SECONDS\", \"SOME_URL\"], \"defaults\": {\"SOME_SECONDS\": \"120\"}}}\n"}, "variables": {"SOME_SECONDS": "600"}}
      """
    When I run "pubfleet variables check"
    Then it fails
    And it prints "o/one: 1 of 1 variables differ from the state"
    When I run "pubfleet variables set --yes"
    Then it succeeds
    And the GitHub repository "o/one" is now:
      """
      {"variables": {"SOME_SECONDS": "120"}}
      """

  Scenario: A value other than the default, or a null default, still has to be set
    Given the state gives "one" the variables "{"SOME_SECONDS": "600", "SOME_URL": "https://example.com"}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"variables\": {\"version\": 2, \"names\": [\"SOME_SECONDS\", \"SOME_URL\"], \"defaults\": {\"SOME_SECONDS\": \"120\", \"SOME_URL\": null}}}\n"}}
      """
    When I run "pubfleet variables check"
    Then it fails
    And it prints "o/one: 2 of 2 variables differ from the state"
    And it prints "SOME_SECONDS is not set; the state has:"
    And it does not print "its default"
