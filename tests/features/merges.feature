Feature: pubfleet merges says whether a green pull request merges by itself
  One rule for the nightly and the console, from the repository's own files.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Scenario: A repository that releases a package and deploys nothing
    Given a file "release.json" holding "{"name": "demo"}"
    When I run "pubfleet merges"
    Then it succeeds

  Scenario Outline: A person merges any other, and it says why
    Given a file "<file>" holding "<text>"
    And a file "pubrules.json" holding "<config>"
    When I run "pubfleet merges"
    Then it fails
    And it prints "<why>"

    Examples:
      | file         | text             | config                | why                                 |
      | README.md    | demo             | {"kind": "utility"}   | this repository releases no package |
      | release.json | {"name": "demo"} | {"kind": "service"}   | this repository deploys on merge    |
      | release.json | {"name": "demo"} | {"deploy": {}}        | this repository deploys on merge    |

  Scenario: One the state marks merges, a deploy included
    Given a file "pubrules.json" holding "{"kind": "service"}"
    When I run "pubfleet merges --queue true"
    Then it succeeds

  Scenario Outline: Where a workflow calls pubhost's Terraform, a person merges whatever else is said
    Given a file "release.json" holding "{"name": "demo"}"
    And a file ".github/workflows/any.yml" holding "<line>"
    When I run "pubfleet merges --queue true"
    Then it fails
    And it prints "merging here applies Terraform, which is left to a person for now"

    Examples:
      | line                                                                      |
      | uses: example-org/pubhost/.github/workflows/terraform.yml@v1              |
      | uses: 'example-org/pubhost/.github/workflows/terraform.yml@v1'            |
      | apply: { uses: example-org/pubhost/.github/workflows/terraform.yml@v1 }   |
      | "uses": "example-org/pubhost/.github/workflows/terraform.yml@v1"          |
      | uses : Example-Org/PubHost/.github/workflows/terraform.yml@v1             |
      | uses: !!str example-org/pubhost/.github/workflows/terraform.yml@v1        |

  Scenario: Also where the name is on the line after
    Given a file "release.json" holding "{"name": "demo"}"
    And a file ".github/workflows/any.yml" holding:
      """
      jobs:
        apply:
          uses: >-
            example-org/pubhost/.github/workflows/terraform.yml@v1
      """
    When I run "pubfleet merges"
    Then it fails
    And it prints "merging here applies Terraform"

  Scenario Outline: What only names it applies nothing
    Given a file "release.json" holding "{"name": "demo"}"
    And a file ".github/workflows/terraform.yml" holding "<line>"
    When I run "pubfleet merges"
    Then it succeeds

    Examples:
      | line                                                           |
      | on: workflow_call                                              |
      | # uses: example-org/pubhost/.github/workflows/terraform.yml@v1 |
      | uses: example-org/pubhost/.github/workflows/deploy.yml@v1      |

  Scenario: The state turns it on
    Given a file "release.json" holding "{"name": "demo"}"
    And a file ".github/workflows/any.yml" holding "uses: example-org/pubhost/.github/workflows/terraform.yml@v1"
    When I run "pubfleet merges --automerge '{"terraform":true}'"
    Then it succeeds

  Scenario Outline: What can't be read is no answer
    Given a file "pubrules.json" holding "<config>"
    When I run "pubfleet merges --automerge <block>"
    Then the exit code is <code>
    And stderr mentions "pubfleet: "

    Examples:
      | config   | block    | code |
      | nonsense | {}       | 65   |
      | {}       | nonsense | 2    |
      | {}       | []       | 2    |
