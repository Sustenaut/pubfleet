Feature: A state file says which repositories an owner has, and a repos file which pubfleet acts on
  How a repository is protected stays in its own pubrules.json. `pubfleet state
  --check` is a state repository's fast check.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Scenario: The board grades what the repos file names, by each one's roles
    Given the build recording, and a repos file with projects
    When I run "pubfleet board --out site --replay recorded.json --repos repos.json"
    Then it succeeds
    And stderr is empty
    And "site/board.json" lists "example-org/pubthing" in the project "pub"
    And "site/board.json" says "example-org/site-thing" has no protection to differ
    And "site/board.json" says "example-org/pubthing" is governed
    And "site/board.json" names its calls under the connector "repos"
    And "site/index.html" shows "example-org/pubthing" in the project "pub"

  Scenario: A repos file the board can't read is reported
    Given a file "repos.json" holding "nonsense"
    When I run "pubfleet board --out site --replay repos.json --repos repos.json"
    Then it fails

  Scenario: pubfleet freshness reports what the file governs, checked out or not
    Given a file "repos.json" holding "{"repositories": [{"repo": "o/here", "govern": true}, {"repo": "o/gone", "govern": true}, {"repo": "o/other"}]}"
    And a file "here/tests/requirements.lock" holding "pubrules @ https://x/download/v0.1.0/pubrules-0.1.0-py3-none-any.whl"
    When I run "pubfleet freshness --repos repos.json ."
    Then it succeeds
    And it prints "| here | 0.1.0 |"
    And it prints "| gone | - |"
    And it prints "not checked out"
    And it does not print "other"

  Scenario: pubfleet freshness needs something to report on
    When I run "pubfleet freshness"
    Then it fails
    And stderr mentions "name the checkouts, or pass --repos FILE"

  Scenario: --repos takes one directory
    Given a file "repos.json" holding "{"repositories": []}"
    When I run "pubfleet freshness --repos repos.json a b"
    Then it fails
    And stderr mentions "--repos takes one directory"

  Scenario: board.yml takes the repos file as an input
    When I parse the workflow "board.yml"
    Then it passes the "repos" input to pubfleet board as a file

  Scenario: A sound state file passes
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"ci / passed\"], \"release_app\": 5925482}}\n"}, "checks": [{"ref": "main", "name": "ci / passed", "status": "completed", "conclusion": "success"}]}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it succeeds
    And it prints "2 repositories of o, all sound"

  Scenario: A state file names a repository that isn't there
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/two does not exist"

  Scenario: A state file names a repository that has moved
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {}
      """
    And the GitHub repository "o/moved" is:
      """
      {"settings": {"renamed_from": "o/two"}}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/two is now o/moved"

  Scenario: A repository to protect needs a protect block
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\"}\n"}}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/one has "protect" on, but its pubrules.json has no protect block"

  Scenario: A repository that keeps its release tags must name the app that pushes them
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"ci / passed\"]}}\n"}}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/one has "protect" on, but its pubrules.json's protect block: tags are kept but no "release_app" is named"

  Scenario: A repository with deploy on needs a deploy block
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "deploy": true}, "two": {"board": true, "protect": false, "govern": false, "deploy": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\", \"deploy\": {\"namespace\": \"one\"}}\n"}}
      """
    And the GitHub repository "o/two" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"service\"}\n"}}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/two has "deploy" on, but its pubrules.json has no deploy block"
    And it does not print "o/one has"

  Scenario: A repository with deploy on and no pubrules.json says so
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "deploy": true}}}"
    And the GitHub repository "o/one" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/one has "deploy" on, but no pubrules.json on its default branch"

  Scenario: The repository the check runs in is read from its own checkout
    Given a file "state.json" holding "{"owner": "o", "repos": {"fleet-state": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And a file "pubrules.json" holding "{"kind": "content", "protect": {"checks": ["state / valid"]}}"
    And the GitHub repository "o/fleet-state" is:
      """
      {"files": {"README.md": "the fleet's state\n"}, "checks": [{"ref": "main", "name": "state / valid", "status": "completed", "conclusion": "success"}]}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    And the environment sets "GITHUB_REPOSITORY" to "o/fleet-state"
    When I run "pubfleet state --check"
    Then it succeeds
    And it prints "2 repositories of o, all sound"

  Scenario: The checkout stands in only for the repository the check runs in
    Given a file "state.json" holding "{"owner": "o", "repos": {"fleet-state": {"board": true, "protect": false, "govern": false, "project": "pub"}, "two": {"board": true, "protect": true, "govern": true}}}"
    And a file "pubrules.json" holding "{"kind": "content", "protect": {"checks": ["state / valid"]}}"
    And the environment sets "GITHUB_REPOSITORY" to "o/fleet-state"
    And the GitHub repository "o/fleet-state" is:
      """
      {}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/two has "protect" on, but no pubrules.json on its default branch"

  Scenario: Without a pubrules.json beside the state file, GitHub's copy is read
    Given a file "state.json" holding "{"owner": "o", "repos": {"fleet-state": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the environment sets "GITHUB_REPOSITORY" to "o/fleet-state"
    And the GitHub repository "o/fleet-state" is:
      """
      {}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/fleet-state has "protect" on, but no pubrules.json on its default branch"

  Scenario: The repos file for deploy lists the repositories the convergence engine walks
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "deploy": true}, "two": {"board": true, "protect": false, "govern": false}}}"
    When I run "pubfleet state --repos-for deploy"
    Then it succeeds
    And it prints "o/one"
    And it does not print "o/two"

  Scenario: The repos file marks the repositories whose deploying pull requests the nightly queues
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": true, "queue": true}, "two": {"board": true, "protect": false, "govern": true, "queue": false}}}"
    When I run "pubfleet state --repos-for govern"
    Then it succeeds
    And it prints "{"repo":"o/one","protect":false,"govern":true,"queue":true}"
    And it prints "{"repo":"o/two","protect":false,"govern":true}"

  Scenario: The repos file for the board names the profiles its repositories are graded by
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "profile": "data"}, "two": {"board": true, "protect": false, "govern": true}}}"
    When I run "pubfleet state --repos-for board"
    Then it succeeds
    And it prints ""profiles":{"o/one":"data"}"

  Scenario: GitHub refusing is not taken for a missing repository
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the "github" integration answers "GET repos/o/two" with 403 and:
      """
      {"message": "Forbidden"}
      """
    And the GitHub repository "o/one" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/two: gh api"

  Scenario: A state file may name a different path
    Given a file "other.json" holding "{"owner": "o", "repos": {}}"
    When I run "pubfleet state --check other.json"
    Then it succeeds
    And it prints "0 repositories of o"

  Scenario: A state file may hold the access block, which pubdeploy checks
    Given a file "state.json" holding "{"owner": "o", "repos": {}, "access": {"version": 1}}"
    When I run "pubfleet state --check"
    Then it succeeds
    And it prints "0 repositories of o"

  Scenario Outline: A state file of the wrong shape is refused, without asking GitHub
    Given a file "state.json" holding "<text>"
    When I run "pubfleet state --check"
    Then it fails
    And it prints "<message>"
    And "github" was called 0 times

    Examples:
      | text                                                                                           | message                          |
      | []                                                                                             | not an object                    |
      | {"repos": {}}                                                                                  | "owner" must be a GitHub owner   |
      | {"owner": 1, "repos": {}}                                                                      | "owner" must be a GitHub owner   |
      | {"owner": "o"}                                                                                 | "repos" must be an object        |
      | {"owner": "o", "repos": {}, "extra": 1}                                                        | extra is not a setting           |
      | {"owner": "o", "repos": {}, "automerge": true}                                                 | automerge block must be an object |
      | {"owner": "o", "repos": {}, "automerge": {"pulumi": true}}                                     | automerge block: pulumi is not a setting |
      | {"owner": "o", "repos": {}, "automerge": {"terraform": 1}}                                     | automerge block: terraform must be true or false |
      | {"owner": "o", "repos": {"a/b": {"board": true, "protect": true, "govern": true}}}             | a/b is not a repository's name   |
      | {"owner": "o", "repos": {"a": 1}}                                                              | its roles must be an object      |
      | {"owner": "o", "repos": {"a": {"board": true, "protect": true}}}                               | "govern" must be true or false   |
      | {"owner": "o", "repos": {"a": {"board": 1, "protect": true, "govern": true}}}                  | "board" must be true or false    |
      | {"owner": "o", "repos": {"a": {"board": true, "protect": true, "govern": true, "x": 1}}}       | x is not a setting               |
      | {"owner": "o", "repos": {"a": {"board": true, "protect": true, "govern": true, "project": 1}}} | "project" must be a name         |
      | {"owner": "o", "repos": {"a": {"board": true, "protect": true, "govern": true, "deploy": 1}}}  | "deploy" must be true or false   |
      | {"owner": "o", "repos": {"a": {"board": true, "protect": true, "govern": true, "queue": 1}}}   | "queue" must be true or false    |
      | {"owner": "o", "repos": {"a": {"board": true, "protect": true, "govern": true, "profile": "x"}}} | "profile" must be one of         |

  Scenario: The repos file carries the state's switches of what merges by itself
    Given a file "state.json" holding "{"owner": "o", "repos": {}, "automerge": {"terraform": true}}"
    When I run "pubfleet state --repos-for govern"
    Then it succeeds
    And it prints "{"repositories":[],"automerge":{"terraform":true}}"

  Scenario: A state file that can't be read says so
    Given a file "state.json" holding "nonsense"
    When I run "pubfleet state --check"
    Then it fails
    And stderr mentions "state.json: Expecting value"

  Scenario: state takes only --check
    When I run "pubfleet state"
    Then it fails

  Scenario: A repository that reports every check it requires passes
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"ci / passed\"], \"release_app\": 5925482}}\n"}, "checks": [{"ref": "main", "name": "ci / passed", "status": "completed", "conclusion": "success"}]}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it succeeds

  Scenario: A check seen only on a recent pull request still counts
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"ci / passed\"], \"release_app\": 5925482}}\n"}, "checks": [{"ref": "main", "name": "other", "status": "completed", "conclusion": "success"}, {"ref": "change", "name": "ci / passed", "status": "completed", "conclusion": "success"}], "pulls": [{"head": "change", "base": "main", "title": "A change", "files": {"change.txt": "changed\n"}, "state": "closed"}]}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it succeeds

  Scenario: A commit status counts as a check too
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"ci / passed\"], \"release_app\": 5925482}}\n"}, "statuses": [{"ref": "main", "context": "ci / passed", "state": "success"}]}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it succeeds

  Scenario: A required check the repository never reports is refused
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"SonarCloud Code Analysis\"], \"release_app\": 5925482}}\n"}, "checks": [{"ref": "main", "name": "ci / passed", "status": "completed", "conclusion": "success"}]}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it fails
    And it prints "o/one requires the check "SonarCloud Code Analysis", which it hasn't reported lately"

  Scenario: Protect off doesn't look at a repository's checks
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"SonarCloud Code Analysis\"], \"release_app\": 5925482}}\n"}, "checks": [{"ref": "main", "name": "ci / passed", "status": "completed", "conclusion": "success"}]}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --check"
    Then it succeeds

  Scenario: Checks that can't be read aren't held against a repository
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": true, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"ci / passed\"], \"release_app\": 5925482}}\n"}}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    And the "github" integration answers "GET repos/o/one/pulls*" with 404 and:
      """
      {"message": "Not Found"}
      """
    When I run "pubfleet state --check"
    Then it succeeds

  Scenario: --discover adds the owner's repositories the state file lacks, by what each one's pubrules.json says
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    And the GitHub repository "o/three" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\", \"protect\": {\"checks\": [\"ci / passed\"], \"release_app\": 5925482}}\n"}, "settings": {"visibility": "public"}, "checks": [{"ref": "main", "name": "ci / passed", "status": "completed", "conclusion": "success"}]}
      """
    And the GitHub repository "o/four" is:
      """
      {"files": {"pubrules.json": "{\"kind\": \"utility\"}\n"}, "settings": {"visibility": "public"}}
      """
    And the GitHub repository "o/five" is:
      """
      {"settings": {"visibility": "public"}}
      """
    And the GitHub repository "o/old" is:
      """
      {"files": {"README.md": "an old repository\n"}, "settings": {"archived": true}}
      """
    And the GitHub repository "o/copy" is:
      """
      {"settings": {"fork_of": "octocat/Hello-World"}}
      """
    When I run "pubfleet state --discover --body body.md"
    Then it succeeds
    And it prints "3"
    And the state file lists only "five, four, one, three, two"
    And the state file lists "three" as on the board with protect on, not governed
    And the state file lists "four" as on the board with protect off, not governed
    And the state file lists "five" as on the board with protect off, not governed
    And the file "body.md" includes "| three | public | on: its pubrules.json has a protect block |"
    And the file "body.md" includes "| five | public | off: no protect block in its pubrules.json |"
    When I run "pubfleet state --check"
    Then it succeeds

  Scenario: --discover names the listed repositories that are archived or gone, and keeps them
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "project": "pub"}, "gone": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {}
      """
    And the GitHub repository "o/new" is:
      """
      {}
      """
    When I run "pubfleet state --discover --body body.md"
    Then it prints "1"
    And the state file lists only "gone, new, one"
    And the file "body.md" includes "never removed by this): `gone`."

  Scenario: --discover with nothing to add changes nothing and writes no description
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false, "project": "pub"}, "two": {"board": true, "protect": false, "govern": true}}}"
    And the GitHub repository "o/one" is:
      """
      {}
      """
    And the GitHub repository "o/two" is:
      """
      {}
      """
    When I run "pubfleet state --discover --body body.md"
    Then it prints "0"
    And the file "body.md" does not exist
