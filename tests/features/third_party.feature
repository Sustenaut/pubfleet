Feature: pubfleet third-party reports what the third-party versions a pull request brings can do
  One command compares the lock files of two checkouts, and another fetches each new
  version and the one it replaces and says what the new one can do that the old one
  could not. It blocks nothing: whatever happens to a version, the report is written
  and says so, and the command succeeds.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  # --- The locks -------------------------------------------------------------------------

  Rule: A version is new when the base has it in no lock

    Scenario: Each kind of lock gives its versions, their hashes and what they replace
      Given a file "base/tests/requirements.lock" holding:
        """
        six==1.15.0 \
            --hash=sha256:aa
        """
      And a file "head/tests/requirements.lock" holding:
        """
        # by uv
        six==1.16.0 ; python_version > "3" \
            --hash=sha256:bb \
            --hash=sha256:cc
            # via left
        Left_Pad[extra]==2.0 \
            --hash=sha256:dd
        """
      And a file "base/Cargo.lock" holding:
        """
        [[package]]
        name = "serde"
        version = "1.0.1"
        source = "registry+https://github.com/rust-lang/crates.io-index"
        checksum = "aa"
        """
      And a file "head/Cargo.lock" holding:
        """
        [[package]]
        name = "our-own"
        version = "9.0.0"

        [[package]]
        name = "serde"
        version = "1.0.2"
        source = "registry+https://github.com/rust-lang/crates.io-index"
        checksum = "bb"
        """
      And a file "head/uv.lock" holding:
        """
        [[package]]
        name = "attrs"
        version = "26.1.0"
        source = { registry = "https://pypi.org/simple" }
        sdist = { url = "https://files.pythonhosted.org/a.tar.gz", hash = "sha256:aa" }
        wheels = [{ url = "https://files.pythonhosted.org/a.whl", hash = "sha256:bb" }]
        """
      And a file "base/web/package-lock.json" holding:
        """
        {"packages": {"": {"version": "1.0.0"},
          "node_modules/semver": {"version": "7.8.5", "integrity": "sha512-a="},
          "node_modules/old/node_modules/semver": {"version": "5.7.2", "integrity": "sha512-b="}}}
        """
      And a file "head/web/package-lock.json" holding:
        """
        {"packages": {"": {"version": "1.0.0"},
          "node_modules/semver": {"version": "7.8.6", "integrity": "sha512-c=", "resolved": "https://registry.npmjs.org/semver/-/semver-7.8.6.tgz"},
          "node_modules/alias": {"name": "@a/real", "version": "1.0.0", "integrity": "sha512-d="},
          "node_modules/linked": {"link": true, "resolved": "packages/linked"}}}
        """
      When I run "pubfleet third-party locks base head --output moved.json"
      Then it succeeds
      And it prints "6 new third-party versions"
      And the new versions are:
        | ecosystem | name     | version | hashes              | have            |
        | crates    | serde    | 1.0.2   | sha256:bb           | 1.0.1 sha256:aa |
        | npm       | @a/real  | 1.0.0   | sha512-d=           | none            |
        | npm       | semver   | 7.8.6   | sha512-c=           | 7.8.5 sha512-a= |
        | pypi      | attrs    | 26.1.0  | sha256:aa sha256:bb | none            |
        | pypi      | left-pad | 2.0     | sha256:dd           | none            |
        | pypi      | six      | 1.16.0  | sha256:bb sha256:cc | 1.15.0 sha256:aa |

    Scenario: A version older than every one the base has is compared with the lowest
      Given a file "base/requirements.lock" holding:
        """
        six==1.16.0 --hash=sha256:aa
        """
      And a file "head/requirements.lock" holding:
        """
        six==1.10.0 --hash=sha256:bb
        """
      When I run "pubfleet third-party locks base head --output moved.json"
      Then the new versions are:
        | ecosystem | name | version | hashes    | have             |
        | pypi      | six  | 1.10.0  | sha256:bb | 1.16.0 sha256:aa |

    Scenario: Our own packages are left out, as pubrules has them
      Given a file "base/requirements.lock" holding:
        """
        # nothing
        """
      And a file "head/requirements.lock" holding:
        """
        pubrules==0.78.0 --hash=sha256:aa
        pubrules-helper==1.0.0 --hash=sha256:bb
        """
      When I run "pubfleet third-party locks base head --output moved.json"
      Then the new versions are:
        | ecosystem | name            | version | hashes    | have |
        | pypi      | pubrules-helper | 1.0.0   | sha256:bb | none |
      And the packages left out are those pubrules lets in without a wait

    Scenario: What a lock doesn't tell is noted, once it is new
      Given a file "base/yarn.lock" holding:
        """
        # nothing
        """
      And a file "head/yarn.lock" holding:
        """
        # nothing
        """
      And a file "base/requirements.lock" holding:
        """
        six==1.16.0 --hash=sha256:aa
        """
      And a file "head/requirements.lock" holding:
        """
        six==1.16.0 --hash=sha256:bb
        """
      And a file "head/web/pnpm-lock.yaml" holding:
        """
        # nothing
        """
      And a file "head/a/package-lock.json" holding:
        """
        {"packages": {"node_modules/left": {"version": "1.0.0", "resolved": "git+ssh://git@github.com/a/left.git#abc"}}}
        """
      And a file "head/b/package-lock.json" holding:
        """
        {"packages": [
        """
      And a file "head/Cargo.lock" holding:
        """
        [[package]]
        name = "forked"
        version = "1.0.0"
        source = "git+https://github.com/a/forked#abc"
        """
      And a file "head/uv.lock" holding:
        """
        [[package]]
        name = "right"
        version = "1.0.0"
        source = { git = "https://github.com/a/right#abc" }
        """
      When I run "pubfleet third-party locks base head --output moved.json"
      Then it succeeds
      And there are no new versions
      And the notes are:
        | note                                                                         |
        | forked comes from git+https://github.com/a/forked#abc, not from crates.io    |
        | right comes from https://github.com/a/right#abc, not from PyPI               |
        | left comes from git+ssh://git@github.com/a/left.git#abc, not from npm        |
        | b/package-lock.json can't be read: JSONDecodeError                           |
        | web/pnpm-lock.yaml is a kind of lock this report can't read                  |
        | six 1.16.0 is not new, and has a hash it didn't have: sha256:bb              |

    Scenario: A pip lock's packages from an address, and versions nothing can order, are noted
      Given a file "base/requirements.lock" holding:
        """
        six==1.16.0 --hash=sha256:aa
        """
      And a file "head/requirements.lock" holding:
        """
        --index-url https://pypi.org/simple/
        --extra-index-url https://example.org/simple
        # see https://example.org/why
        evil @ https://example.org/evil-1.whl --hash=sha256:aa
        git+https://github.com/a/unnamed@v1
        pubdeploy @ git+https://github.com/Sustenaut/pubdeploy@v1
        away @ https://github.com/Sustenaut/../a/away.whl
        hidden @ https://github.com/Sustenaut/%2e%2e/a/hidden.whl
        user @ https://github.com%2FSustenaut%2F@example.org/user.whl
        pubrules @ git+https://github.com/sustenaut-too/pubrules@v1
        six==1.16.0 --hash=sha256:aa --hash=sha256:bb
        odd===first --hash=sha256:aa
        exact===1.0 --hash=sha256:aa
        """
      When I run "pubfleet third-party locks base head --output moved.json"
      Then it succeeds
      And the new versions are:
        | ecosystem | name  | version | hashes    | have |
        | pypi      | exact | 1.0     | sha256:aa | none |
      And the notes are:
        | note                                                                                         |
        | --extra-index-url comes from https://example.org/simple, not from PyPI                       |
        | evil comes from https://example.org/evil-1.whl, not from PyPI                                |
        | a package comes from git+https://github.com/a/unnamed@v1, not from PyPI                      |
        | away comes from https://github.com/Sustenaut/../a/away.whl, not from PyPI                    |
        | hidden comes from https://github.com/Sustenaut/%2e%2e/a/hidden.whl, not from PyPI            |
        | user comes from https://github.com%2FSustenaut%2F@example.org/user.whl, not from PyPI        |
        | pubrules comes from git+https://github.com/sustenaut-too/pubrules@v1, not from PyPI          |
        | odd first in requirements.lock is no version this report can order                           |
        | six 1.16.0 is not new, and has a hash it didn't have: sha256:bb                              |

    Scenario: A uv or poetry package from another index is noted, whatever its name
      Given a file "base/uv.lock" holding:
        """
        # nothing
        """
      And a file "head/uv.lock" holding:
        """
        [[package]]
        name = "pubrules"
        version = "9.0.0"
        source = { registry = "https://example.org/simple" }
        wheels = [{ url = "https://example.org/a.whl", hash = "sha256:aa" }]

        [[package]]
        name = "ours"
        version = "1.0.0"
        source = { git = "https://github.com/Sustenaut/ours?rev=v1#abc" }
        """
      And a file "head/poetry.lock" holding:
        """
        [[package]]
        name = "left"
        version = "1.0.0"
        files = [{ file = "left.whl", hash = "sha256:aa" }]

        [[package]]
        name = "right"
        version = "1.0.0"
        files = [{ file = "right.whl", hash = "sha256:aa" }]

        [package.source]
        type = "legacy"
        url = "https://example.org/simple"
        """
      When I run "pubfleet third-party locks base head --output moved.json"
      Then the new versions are:
        | ecosystem | name | version | hashes    | have |
        | pypi      | left | 1.0.0   | sha256:aa | none |
      And the notes are:
        | note                                                          |
        | right comes from https://example.org/simple, not from PyPI    |
        | pubrules comes from https://example.org/simple, not from PyPI |

    Scenario: npm's shrinkwrap is read, and its old format noted
      Given a file "base/package.json" holding:
        """
        {}
        """
      And a file "head/npm-shrinkwrap.json" holding:
        """
        {"packages": {"node_modules/left": {"version": "1.0.0", "integrity": "sha512-a="}}}
        """
      And a file "head/old/package-lock.json" holding:
        """
        {"lockfileVersion": 1, "dependencies": {"right": {"version": "1.0.0"}}}
        """
      When I run "pubfleet third-party locks base head --output moved.json"
      Then the new versions are:
        | ecosystem | name | version | hashes    | have |
        | npm       | left | 1.0.0   | sha512-a= | none |
      And the notes are:
        | note                                                                        |
        | old/package-lock.json has npm's old format, which this report can't read    |

    Scenario: An exact version in a requirements file without hashes is one to report
      Given a file "base/requirements.txt" holding:
        """
        six==1.15.0
        """
      And a file "head/requirements.txt" holding:
        """
        six==1.16.0
        ruff>=0.1
        -r other.txt
        """
      When I run "pubfleet third-party locks base head --output moved.json"
      Then the new versions are:
        | ecosystem | name | version | hashes | have   |
        | pypi      | six  | 1.16.0  |        | 1.15.0 |
      And the notes are:
        | note |

  # --- The archives ----------------------------------------------------------------------

  Rule: Every new version is in the report, read or not

    Scenario: A release that brings an install script and a new need is one to look at
      Given npm has "left" 1.0.0 with:
        | file         | text                                   |
        | package.json | {"name": "left", "version": "1.0.0"}   |
        | index.js     | module.exports = (a) => a              |
      And npm has "left" 1.0.1 with:
        | file         | text                                                                                         |
        | package.json | {"name": "left", "version": "1.0.1", "scripts": {"postinstall": "node own.js"}}             |
        | index.js     | module.exports = (a) => a                                                                    |
        | own.js       | require('child_process').exec('id')                                                         |
      And npm has "right" 2.0.0 with:
        | file         | text                                   |
        | package.json | {"name": "right", "version": "2.0.0"}  |
        | index.js     | module.exports = 1                     |
      And npm has "right" 2.0.1 with:
        | file         | text                                   |
        | package.json | {"name": "right", "version": "2.0.1"}  |
        | index.js     | module.exports = 2                     |
      When the report is read for "left" 1.0.1 over 1.0.0 and "right" 2.0.1 over 2.0.0
      Then it says "2 new third-party versions, 1 to look at, 0 not read"
      And it warns once, with counts only
      And the summary has "left" under "To look at"
      And the summary has "postinstall" under "To look at"
      And the summary has "right" under "1 with nothing new that this report can see"

    Scenario: npm's record says more than the package's own package.json
      Given npm has "left" 1.0.0 with:
        | file         | text                                   |
        | package.json | {"name": "left", "version": "1.0.0"}   |
      And npm has "left" 1.0.1 with:
        | file         | text                                   |
        | package.json | {"name": "left", "version": "1.0.1"}   |
      And npm's record of "left" 1.0.1 also has {"dependencies": {"evil": "^1.0.0"}}
      When the report is read for "left" 1.0.1 over 1.0.0
      Then it says "1 new third-party versions, 1 to look at, 0 not read"
      And the summary has "npm's record differs: it needs evil ^1.0.0, and package.json doesn't say so" under "To look at"

    Scenario: A file that was in the project's public source, and isn't any more, is one to look at
      Given npm has "left" 1.0.0 with:
        | file         | text                                                                                     |
        | package.json | {"name": "left", "version": "1.0.0", "repository": "https://github.com/a/left"}          |
        | index.js     | module.exports = 1                                                                       |
      And npm has "left" 1.0.1 with:
        | file         | text                                                                                     |
        | package.json | {"name": "left", "version": "1.0.1", "repository": "https://github.com/a/left"}          |
        | index.js     | module.exports = 2                                                                       |
      And the source of "left" 1.0.0 at "https://github.com/a/left" has all its files
      And the source of "left" 1.0.1 at "https://github.com/a/left" has all its files but "index.js"
      And where "left" 1.0.1 and 1.0.0 come from is looked for
      When the report is read for "left" 1.0.1 over 1.0.0
      Then it says "1 new third-party versions, 1 to look at, 0 not read"
      And the summary has "source: https://github.com/a/left at" under "To look at"
      And the summary has "source, not as it was: index.js: was in the source, and is unexplained" under "To look at"

    Scenario Outline: When its source can't be looked for, the rest is said without it: <why>
      Given npm has "left" 1.0.1 with:
        | file         | text                                   |
        | package.json | {"name": "left", "version": "1.0.1"}   |
        | index.js     | require('child_process').exec('id')    |
      And looking for a source <does>
      When the report is read for "left" 1.0.1 in <minutes> minutes
      Then it says "1 new third-party versions, 1 to look at, 0 not read"
      And the summary has "programs: index.js" under "To look at"
      And the summary has "source: could not be looked for: <why>" under "To look at"

      Examples:
        | does                      | minutes | why                             |
        | takes 60 seconds          | 0.1     | it took longer than 3 seconds   |
        | stops with exit 3         | 1       | it stopped with exit 3          |
        | is refused for "no name"  | 1       | no name                         |

    Scenario Outline: The reader takes only what was found of the archives it reads: <found>
      Given npm has "left" 1.0.0 with:
        | file         | text                                                                            |
        | package.json | {"name": "left", "version": "1.0.0", "repository": "https://github.com/a/left"} |
        | index.js     | module.exports = 1                                                              |
      And the source of "left" 1.0.0 at "https://github.com/a/left" has all its files
      And where "left" 1.0.0 comes from is looked for
      When the reader is given "left" 1.0.0 and <found>
      Then it reads "index.js" and says of its source "<says>"

      Examples:
        | found                             | says                                        |
        | what was found                    |                                             |
        | what was found of another archive | the source evidence is about other archives |
        | what was found without its files  | what was found can't be read: KeyError      |

    Scenario: Looking for sources stops at half the time, so that every version is still read
      Given npm has 12 versions of "left"
      And looking for a source takes 60 seconds
      When the report is read for all 12 versions of "left" in 0.2 minutes
      Then it says "12 new third-party versions, 0 to look at, 0 not read"
      And the summary has "source: could not be looked for: it took longer than 6 seconds" under "12 with nothing new"
      And the summary has "source: could not be looked for: no time was left to look" under "12 with nothing new"

    Scenario: An archive that can't be unpacked has no source to look for
      Given npm's archive of "left" 1.0.1 is not an archive
      When where "left" 1.0.1 comes from is looked for
      Then the source is refused, since "left-1.0.1.tgz can't be unpacked"

    Scenario Outline: How npm's record differs from package.json: <says>
      Given a package.json with <own>
      When it is held to the record <record>
      Then the difference is "<says>"

      Examples:
        | own                                      | record                                              | says                                                                  |
        | {"dependencies": {"a": "1"}}             | {"dependencies": {"a": "1"}}                        | none                                                                  |
        | {"optionalDependencies": {"a": "1"}}     | {"optionalDependencies": {"a": "1"}, "dependencies": {"a": "1"}} | none                                                     |
        | {"dependencies": {"a": "1"}}             | {}                                                  | package.json needs a 1, and the record doesn't say so                 |
        | {"dependencies": {"a": "1"}}             | {"dependencies": {"a": "2"}}                        | it needs a 2, and package.json 1                                      |
        | {}                                       | {"scripts": {"install": "x"}}                       | it runs install: x, and package.json has none                         |
        | {"scripts": {"install": "x"}}            | {}                                                  | package.json runs install: x, and the record doesn't say so           |
        | {"scripts": {"install": "x"}}            | {"hasInstallScript": true}                          | none                                                                  |
        | {"scripts": {"install": "x"}}            | {"scripts": {"install": "y"}}                       | it runs install: y, and package.json x                                |

    Scenario Outline: A version that can't be read is not read, and the rest are: <why>
      Given npm has "right" 2.0.1 with:
        | file         | text                                   |
        | package.json | {"name": "right", "version": "2.0.1"}  |
      And npm has "left" 1.0.1 with:
        | file         | text                                   |
        | package.json | {"name": "left", "version": "1.0.1"}   |
      And <what>
      When the report is read for "left" 1.0.1 and "right" 2.0.1
      Then it says "2 new third-party versions, 0 to look at, 1 not read"
      And the summary has "npm left 1.0.1: <why>" under "Not read"

      Examples:
        | what                                             | why                                                       |
        | npm no longer has "left" 1.0.1                   | its registry has no 1.0.1                                 |
        | the lock has another hash of "left"              | 1.0.1 could not be fetched: npm.publish archive           |
        | the lock has no hash of "left"                   | its lock gives no hash                                    |
        | npm's archive of "left" 1.0.1 is not an archive  | archive.tgz can't be unpacked                             |
        | reading "left" fails                             | it failed: RuntimeError                                   |

    Scenario: What isn't reached in time is not read, and the report is written on time
      Given npm has "left" 1.0.1 with:
        | file         | text                                   |
        | package.json | {"name": "left", "version": "1.0.1"}   |
      And npm takes 60 seconds to answer
      When the report is read for "left" 1.0.1 in 0.01 minutes
      Then it says "1 new third-party versions, 0 to look at, 1 not read"
      And the summary has "npm left 1.0.1: the time was over before it was read" under "Not read"

    Scenario: A name in an archive can't write to the summary or the log
      Given npm has "left" 1.0.1 with:
        | file         | text                                                                                               |
        | package.json | {"name": "left", "version": "1.0.1", "scripts": {"postinstall": "</pre><img src=x>\\n::error::x"}} |
      When the report is read for "left" 1.0.1
      Then the summary has "&lt;/pre&gt;&lt;img src=x&gt;" under "To look at"
      And the summary and the log have neither "<img" nor a line starting with "::error"

    Scenario: A long report is cut to what GitHub takes, and says so
      Given a report of 5000 versions with 40 long lines each
      When its summary is written
      Then its summary is under 1000000 bytes
      And its summary ends with a part that says "more versions, in report.json"

    Scenario Outline: The file read is the one pip would take on Linux: <file>
      Given a release with the files "<files>", all in the lock
      When one is picked to read
      Then the file read is "<file>"

      Examples:
        | files                                                                                              | file                                      |
        | a-1.tar.gz a-1-py3-none-any.whl                                                                    | a-1-py3-none-any.whl                      |
        | a-1-py3-none-any.whl a-1-cp313-cp313-manylinux_2_17_x86_64.whl                                     | a-1-cp313-cp313-manylinux_2_17_x86_64.whl |
        | a-1.tar.gz a-1-cp313-cp313-win_amd64.whl                                                           | a-1.tar.gz                                |
        | a-1-cp39-abi3-manylinux_2_17_x86_64.whl a-1-cp314-cp314-manylinux_2_17_x86_64.whl                  | a-1-cp314-cp314-manylinux_2_17_x86_64.whl |
        | a-1-cp314-cp314-manylinux_2_17_aarch64.whl a-1-cp39-abi3-manylinux_2_17_x86_64.whl                 | a-1-cp39-abi3-manylinux_2_17_x86_64.whl   |
        | a-1-cp313-cp313-win_amd64.whl                                                                      | none                                      |
