"""Unmodified OFS v0.2.0 schemas bundled as Python data for offline wheel installs.

Source: https://github.com/warpdotdev/open-factory-spec
License: MIT, copyright (c) 2026 Warp; see _license.py.
Generated from pinned upstream UTF-8 files; do not edit schema text.
"""

UPSTREAM_COMMIT_V020 = "b1eb020dfc8de1c475c6bfdc8d2a9b6274370785"
SCHEMA_TEXTS_V020 = {
    "automation.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "automations/<name>/automation.md frontmatter (0.2.0)",\n'
    '  "description": "YAML frontmatter of an automation file. The automation\'s identity comes from its directory name. The Markdown body after the closing frontmatter fence is the run prompt.",\n'
    '  "type": "object",\n'
    '  "required": [\n'
    '    "triggers"\n'
    "  ],\n"
    '  "additionalProperties": false,\n'
    '  "patternProperties": {\n'
    '    "^x-": {}\n'
    "  },\n"
    '  "properties": {\n'
    '    "displayName": {\n'
    '      "$ref": "common.schema.json#/$defs/nullableNonEmptyString",\n'
    '      "description": "Optional display label. Canonical identity still comes from the directory name."\n'
    "    },\n"
    '    "enabled": {\n'
    '      "type": "boolean",\n'
    '      "default": true,\n'
    '      "description": "Whether this automation actively dispatches runs. Defaults to true."\n'
    "    },\n"
    '    "worker": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Directory name of the target worker. Defaults to the foreman worker when omitted. Mutually exclusive with stage."\n'
    "    },\n"
    '    "stage": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Name of the blueprint stage that receives triggered events. Requires a blueprint and is mutually exclusive with worker and per-run overrides."\n'
    "    },\n"
    '    "model": {\n'
    '      "$ref": "common.schema.json#/$defs/modelOverride"\n'
    "    },\n"
    '    "harness": {\n'
    '      "$ref": "common.schema.json#/$defs/harnessOverride"\n'
    "    },\n"
    '    "runner": {\n'
    '      "$ref": "common.schema.json#/$defs/runnerRef"\n'
    "    },\n"
    '    "secrets": {\n'
    '      "$ref": "common.schema.json#/$defs/secrets"\n'
    "    },\n"
    '    "mcpServers": {\n'
    '      "$ref": "common.schema.json#/$defs/mcpServers"\n'
    "    },\n"
    '    "requiredRepos": {\n'
    '      "$ref": "common.schema.json#/$defs/requiredRepos",\n'
    '      "description": "Repositories eagerly prepared for runs triggered by this automation, in addition to the target worker\'s requiredRepos."\n'
    "    },\n"
    '    "triggers": {\n'
    '      "type": "array",\n'
    '      "minItems": 1,\n'
    '      "items": {\n'
    '        "$ref": "#/$defs/trigger"\n'
    "      },\n"
    '      "description": "One or more event or schedule triggers that invoke this automation."\n'
    "    }\n"
    "  },\n"
    '  "allOf": [\n'
    "    {\n"
    '      "$ref": "common.schema.json#/$defs/modelXorHarnessOptional"\n'
    "    },\n"
    "    {\n"
    '      "if": {\n'
    '        "required": [\n'
    '          "stage"\n'
    "        ]\n"
    "      },\n"
    '      "then": {\n'
    '        "not": {\n'
    '          "anyOf": [\n'
    "            {\n"
    '              "required": [\n'
    '                "worker"\n'
    "              ]\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "model"\n'
    "              ]\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "harness"\n'
    "              ]\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "runner"\n'
    "              ]\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "secrets"\n'
    "              ]\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "mcpServers"\n'
    "              ]\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "requiredRepos"\n'
    "              ]\n"
    "            }\n"
    "          ]\n"
    "        }\n"
    "      }\n"
    "    }\n"
    "  ],\n"
    '  "$defs": {\n'
    '    "inlineSchedule": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "cron"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "An inline cron schedule declaration on a scheduled trigger.",\n'
    '      "properties": {\n'
    '        "name": {\n'
    '          "$ref": "common.schema.json#/$defs/optionalText",\n'
    '          "description": "Stable identity for this schedule within the automation. At most one inline schedule may omit name."\n'
    "        },\n"
    '        "cron": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "pattern": "^\\\\s*(@(annually|yearly|monthly|weekly|daily|midnight|hourly)|@every\\\\s+\\\\S+|(\\\\S+\\\\s+){4}\\\\S+)\\\\s*$",\n'
    '          "description": "Five-field UTC cron expression or standard descriptor (@daily, @hourly, @every 1h)."\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "trigger": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "provider",\n'
    '        "event"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "provider": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "examples": [\n'
    '            "github",\n'
    '            "gitlab",\n'
    '            "linear",\n'
    '            "jira",\n'
    '            "slack",\n'
    '            "schedule",\n'
    '            "webhook"\n'
    "          ],\n"
    '          "description": "Event source provider identifier."\n'
    "        },\n"
    '        "event": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "examples": [\n'
    '            "pull_request_opened",\n'
    '            "issue_created",\n'
    '            "cron_fired",\n'
    '            "received"\n'
    "          ],\n"
    '          "description": "Event kind emitted by provider."\n'
    "        },\n"
    '        "filter": {\n'
    '          "type": "object",\n'
    '          "description": "Provider- and event-specific filter predicates combined with logical AND. Absent keys act as wildcards."\n'
    "        },\n"
    '        "schedule": {\n'
    '          "$ref": "#/$defs/inlineSchedule"\n'
    "        }\n"
    "      },\n"
    '      "allOf": [\n'
    "        {\n"
    '          "if": {\n'
    '            "required": [\n'
    '              "provider",\n'
    '              "event"\n'
    "            ],\n"
    '            "properties": {\n'
    '              "provider": {\n'
    '                "const": "schedule"\n'
    "              },\n"
    '              "event": {\n'
    '                "const": "cron_fired"\n'
    "              }\n"
    "            }\n"
    "          },\n"
    '          "then": {\n'
    '            "required": [\n'
    '              "schedule"\n'
    "            ]\n"
    "          },\n"
    '          "else": {\n'
    '            "not": {\n'
    '              "required": [\n'
    '                "schedule"\n'
    "              ]\n"
    "            }\n"
    "          }\n"
    "        }\n"
    "      ]\n"
    "    }\n"
    "  }\n"
    "}\n",
    "benchmark-suite.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "benchmarks/<suite-slug>/suite.yaml (0.2.0)",\n'
    '  "description": "A benchmark suite manifest. The directory segment is a stable filesystem slug; name is the suite\'s display identity. Each entry in tasks names a file at benchmarks/<suite-slug>/tasks/<task-slug>.yaml.",\n'
    '  "type": "object",\n'
    '  "required": [\n'
    '    "name"\n'
    "  ],\n"
    '  "additionalProperties": false,\n'
    '  "patternProperties": {\n'
    '    "^x-": {}\n'
    "  },\n"
    '  "properties": {\n'
    '    "name": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Suite display name (unique across the Factory)."\n'
    "    },\n"
    '    "description": {\n'
    '      "$ref": "common.schema.json#/$defs/optionalText"\n'
    "    },\n"
    '    "worker": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Directory name of the worker benchmarked by this suite. Mutually exclusive with stage and scopeMode."\n'
    "    },\n"
    '    "stage": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Blueprint stage benchmarked by this suite. Requires a blueprint. Mutually exclusive with worker and scopeMode."\n'
    "    },\n"
    '    "scopeMode": {\n'
    '      "$ref": "common.schema.json#/$defs/taskScopeMode"\n'
    "    },\n"
    '    "correctnessScorer": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "Optional overrides for the built-in correctness scorer used during benchmark trials.",\n'
    '      "properties": {\n'
    '        "runner": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "        },\n"
    '        "model": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "configurations": {\n'
    '      "type": "array",\n'
    '      "minItems": 1,\n'
    '      "items": {\n'
    '        "$ref": "#/$defs/configuration"\n'
    "      },\n"
    '      "description": "Named worker/model/harness matrix variants to compare across the suite\'s tasks."\n'
    "    },\n"
    '    "tasks": {\n'
    '      "type": "array",\n'
    '      "uniqueItems": true,\n'
    '      "items": {\n'
    '        "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "      },\n"
    '      "description": "Ordered list of task slugs corresponding 1:1 with files under benchmarks/<suite-slug>/tasks/<task-slug>.yaml."\n'
    "    }\n"
    "  },\n"
    '  "oneOf": [\n'
    "    {\n"
    '      "required": [\n'
    '        "worker"\n'
    "      ],\n"
    '      "not": {\n'
    '        "anyOf": [\n'
    "          {\n"
    '            "required": [\n'
    '              "stage"\n'
    "            ]\n"
    "          },\n"
    "          {\n"
    '            "required": [\n'
    '              "scopeMode"\n'
    "            ]\n"
    "          }\n"
    "        ]\n"
    "      }\n"
    "    },\n"
    "    {\n"
    '      "required": [\n'
    '        "stage"\n'
    "      ],\n"
    '      "not": {\n'
    '        "anyOf": [\n'
    "          {\n"
    '            "required": [\n'
    '              "worker"\n'
    "            ]\n"
    "          },\n"
    "          {\n"
    '            "required": [\n'
    '              "scopeMode"\n'
    "            ]\n"
    "          }\n"
    "        ]\n"
    "      }\n"
    "    },\n"
    "    {\n"
    '      "required": [\n'
    '        "scopeMode"\n'
    "      ],\n"
    '      "not": {\n'
    '        "anyOf": [\n'
    "          {\n"
    '            "required": [\n'
    '              "worker"\n'
    "            ]\n"
    "          },\n"
    "          {\n"
    '            "required": [\n'
    '              "stage"\n'
    "            ]\n"
    "          }\n"
    "        ]\n"
    "      }\n"
    "    }\n"
    "  ],\n"
    '  "$defs": {\n'
    '    "configuration": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "name"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "name": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "description": "Variant name (unique within the suite)."\n'
    "        },\n"
    '        "workers": {\n'
    '          "type": "array",\n'
    '          "items": {\n'
    '            "$ref": "#/$defs/workerOverride"\n'
    "          },\n"
    '          "description": "Per-worker model or harness overrides applied in this configuration."\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "workerOverride": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "worker"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "worker": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "description": "Directory name of the worker to override."\n'
    "        },\n"
    '        "model": {\n'
    '          "$ref": "common.schema.json#/$defs/modelDefault"\n'
    "        },\n"
    '        "harness": {\n'
    '          "type": "object",\n'
    '          "required": [\n'
    '            "type",\n'
    '            "model"\n'
    "          ],\n"
    '          "additionalProperties": false,\n'
    '          "patternProperties": {\n'
    '            "^x-": {}\n'
    "          },\n"
    '          "properties": {\n'
    '            "type": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            },\n"
    '            "model": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            },\n"
    '            "auth": {\n'
    '              "$ref": "common.schema.json#/$defs/harnessAuth"\n'
    "            }\n"
    "          }\n"
    "        }\n"
    "      },\n"
    '      "allOf": [\n'
    "        {\n"
    '          "$ref": "common.schema.json#/$defs/modelXorHarnessRequired"\n'
    "        }\n"
    "      ]\n"
    "    }\n"
    "  }\n"
    "}\n",
    "benchmark-task.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "benchmarks/<suite-slug>/tasks/<task-slug>.yaml (0.2.0)",\n'
    '  "description": "One benchmark task referenced by its parent suite manifest\'s tasks list. The file name without extension is the task\'s stable slug, distinct from its title.",\n'
    '  "type": "object",\n'
    '  "required": [\n'
    '    "title",\n'
    '    "prompt",\n'
    '    "successCriteria"\n'
    "  ],\n"
    '  "additionalProperties": false,\n'
    '  "patternProperties": {\n'
    '    "^x-": {}\n'
    "  },\n"
    '  "properties": {\n'
    '    "title": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Human-readable task display title."\n'
    "    },\n"
    '    "prompt": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Input prompt dispatched to start the benchmark trial."\n'
    "    },\n"
    '    "successCriteria": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Rubric or expected outcome used to judge whether a trial succeeded."\n'
    "    },\n"
    '    "tags": {\n'
    '      "type": "array",\n'
    '      "items": {\n'
    '        "type": "string"\n'
    "      },\n"
    '      "description": "Optional labels for grouping and filtering benchmark tasks."\n'
    "    },\n"
    '    "startingRepoRefs": {\n'
    '      "type": "array",\n'
    '      "description": "Repositories pinned to exact 40-character commit SHAs that the trial starts from. Each entry is either shorthand \\"<host>:<owner>/<repo>@<commit-sha>\\" or the structured object form.",\n'
    '      "items": {\n'
    '        "oneOf": [\n'
    "          {\n"
    '            "type": "string",\n'
    '            "pattern": "^[^\\\\s/:@]+:[^\\\\s/:@]+(/[^\\\\s/:@]+)+@[0-9a-fA-F]{40}$",\n'
    '            "description": "Shorthand form: \\"<host>:<owner>/<repo>@<commit-sha>\\" with a full 40-character hex commit SHA."\n'
    "          },\n"
    "          {\n"
    '            "type": "object",\n'
    '            "required": [\n'
    '              "codeForge",\n'
    '              "owner",\n'
    '              "repo",\n'
    '              "ref"\n'
    "            ],\n"
    '            "additionalProperties": false,\n'
    '            "patternProperties": {\n'
    '              "^x-": {}\n'
    "            },\n"
    '            "properties": {\n'
    '              "codeForge": {\n'
    '                "$ref": "common.schema.json#/$defs/codeForge"\n'
    "              },\n"
    '              "owner": {\n'
    '                "type": "string",\n'
    '                "pattern": "^[^\\\\s/:@]+(/[^\\\\s/:@]+)*$",\n'
    '                "description": "Repository owner or nested namespace (one or more \'/\'-joined segments)."\n'
    "              },\n"
    '              "repo": {\n'
    '                "type": "string",\n'
    '                "pattern": "^[^\\\\s/:@]+$",\n'
    '                "description": "Repository name (single segment)."\n'
    "              },\n"
    '              "ref": {\n'
    '                "type": "string",\n'
    '                "pattern": "^[0-9a-fA-F]{40}$",\n'
    '                "description": "Full 40-character hexadecimal commit SHA."\n'
    "              }\n"
    "            }\n"
    "          }\n"
    "        ]\n"
    "      }\n"
    "    }\n"
    "  }\n"
    "}\n",
    "common.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "Shared Open Factory Spec Definitions (0.2.0)",\n'
    '  "description": "Reusable definitions shared across Open Factory Spec 0.2.0 documents.",\n'
    '  "$defs": {\n'
    '    "sharedBlueprintRef": {\n'
    '      "type": "string",\n'
    '      "pattern": "^warp/[a-z0-9][a-z0-9_-]*@[^@\\\\s][^@\\\\r\\\\n]*$",\n'
    '      "description": "Versioned shared blueprint reference: warp/<name>@<selector>. The runtime validates the version selector."\n'
    "    },\n"
    '    "sharedWorkerRef": {\n'
    '      "type": "string",\n'
    '      "pattern": "^warp/[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*@[^@\\\\s][^@\\\\r\\\\n]*$",\n'
    '      "description": "Versioned shared worker reference: warp/<roster>/<name>@<selector>. The runtime validates the version selector."\n'
    "    },\n"
    '    "sharedWorkerName": {\n'
    '      "type": "string",\n'
    '      "pattern": "^warp/[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*$",\n'
    '      "description": "Unversioned shared worker name, for worker replacements."\n'
    "    },\n"
    '    "promptParam": {\n'
    '      "oneOf": [\n'
    "        {\n"
    '          "$ref": "#/$defs/nonEmptyString"\n'
    "        },\n"
    "        {\n"
    '          "type": "object",\n'
    '          "required": [\n'
    '            "text"\n'
    "          ],\n"
    '          "additionalProperties": false,\n'
    '          "properties": {\n'
    '            "text": {\n'
    '              "$ref": "#/$defs/nonEmptyString"\n'
    "            }\n"
    "          }\n"
    "        }\n"
    "      ],\n"
    '      "description": "A string to select a choice or supply text, or an explicit text object for a text slot."\n'
    "    },\n"
    '    "nonEmptyString": {\n'
    '      "type": "string",\n'
    '      "minLength": 1,\n'
    '      "pattern": "\\\\S",\n'
    '      "description": "A string containing at least one non-whitespace character."\n'
    "    },\n"
    '    "nullableNonEmptyString": {\n'
    '      "type": [\n'
    '        "string",\n'
    '        "null"\n'
    "      ],\n"
    '      "if": {\n'
    '        "type": "string"\n'
    "      },\n"
    '      "then": {\n'
    '        "minLength": 1,\n'
    '        "pattern": "\\\\S"\n'
    "      },\n"
    '      "description": "A non-empty string override, or null to inherit."\n'
    "    },\n"
    '    "clearableString": {\n'
    '      "type": [\n'
    '        "string",\n'
    '        "null"\n'
    "      ],\n"
    '      "description": "A string override. Null or an empty string explicitly clears an inherited value; omitting the field inherits it."\n'
    "    },\n"
    '    "optionalText": {\n'
    '      "type": [\n'
    '        "string",\n'
    '        "null"\n'
    "      ],\n"
    '      "description": "Optional free-form text. Null is equivalent to omitting the field."\n'
    "    },\n"
    '    "codeForge": {\n'
    '      "type": "string",\n'
    '      "minLength": 1,\n'
    '      "pattern": "\\\\S",\n'
    '      "examples": [\n'
    '        "github",\n'
    '        "gitlab",\n'
    '        "azure-devops",\n'
    '        "bitbucket"\n'
    "      ],\n"
    '      "description": "Identifier for the code hosting platform (for example github, gitlab, or azure-devops)."\n'
    "    },\n"
    '    "workerRole": {\n'
    '      "type": [\n'
    '        "string",\n'
    '        "null"\n'
    "      ],\n"
    '      "enum": [\n'
    '        "foreman",\n'
    '        "triage",\n'
    '        "spec",\n'
    '        "implement",\n'
    '        "review",\n'
    '        "verify",\n'
    '        "custom",\n'
    "        null\n"
    "      ],\n"
    '      "description": "Role of a worker in the Factory. Exactly one effective worker must be the foreman after resolving shared components. Omission inherits from a shared worker when present, otherwise defaults to custom; null defaults to custom."\n'
    "    },\n"
    '    "secretName": {\n'
    '      "$ref": "#/$defs/nonEmptyString",\n'
    '      "description": "Logical name of a secret provided by the runtime environment. Secret values are never embedded in Factory files."\n'
    "    },\n"
    '    "secrets": {\n'
    '      "type": "array",\n'
    '      "items": {\n'
    '        "$ref": "#/$defs/secretName"\n'
    "      },\n"
    '      "description": "Secret names exposed to a run. Declaring this field on a worker, automation, or scorer replaces the inherited list rather than merging."\n'
    "    },\n"
    '    "uniqueSecrets": {\n'
    '      "type": "array",\n'
    '      "items": {\n'
    '        "$ref": "#/$defs/secretName"\n'
    "      },\n"
    '      "uniqueItems": true,\n'
    '      "description": "Unique secret names available at the Factory level."\n'
    "    },\n"
    '    "mcpServers": {\n'
    '      "type": "object",\n'
    '      "propertyNames": {\n'
    '        "$ref": "#/$defs/nonEmptyString"\n'
    "      },\n"
    '      "additionalProperties": {\n'
    '        "$ref": "#/$defs/mcpServerEntry"\n'
    "      },\n"
    '      "description": "MCP servers keyed by the name exposed to the agent. Declaring this field on a worker, automation, or scorer replaces the inherited map rather than merging."\n'
    "    },\n"
    '    "mcpServerEntry": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "command": {\n'
    '          "$ref": "#/$defs/nonEmptyString",\n'
    '          "description": "Executable command for stdio transport."\n'
    "        },\n"
    '        "args": {\n'
    '          "type": "array",\n'
    '          "items": {\n'
    '            "type": "string"\n'
    "          },\n"
    '          "description": "Command-line arguments for stdio transport. Valid only alongside command."\n'
    "        },\n"
    '        "env": {\n'
    '          "type": "object",\n'
    '          "additionalProperties": {\n'
    '            "type": "string"\n'
    "          },\n"
    '          "description": "Environment variables for stdio transport. Valid only alongside command."\n'
    "        },\n"
    '        "url": {\n'
    '          "type": "string",\n'
    '          "pattern": "^\\\\s*[hH][tT][tT][pP][sS]?://[^/\\\\s]+",\n'
    '          "description": "Absolute HTTP or HTTPS URL for remote MCP transport."\n'
    "        },\n"
    '        "headers": {\n'
    '          "type": "object",\n'
    '          "additionalProperties": {\n'
    '            "type": "string"\n'
    "          },\n"
    '          "description": "HTTP headers for remote transport. Valid only alongside url."\n'
    "        }\n"
    "      },\n"
    '      "oneOf": [\n'
    "        {\n"
    '          "required": [\n'
    '            "command"\n'
    "          ]\n"
    "        },\n"
    "        {\n"
    '          "required": [\n'
    '            "url"\n'
    "          ]\n"
    "        }\n"
    "      ],\n"
    '      "allOf": [\n'
    "        {\n"
    '          "if": {\n'
    '            "not": {\n'
    '              "required": [\n'
    '                "command"\n'
    "              ]\n"
    "            }\n"
    "          },\n"
    '          "then": {\n'
    '            "not": {\n'
    '              "anyOf": [\n'
    "                {\n"
    '                  "required": [\n'
    '                    "args"\n'
    "                  ]\n"
    "                },\n"
    "                {\n"
    '                  "required": [\n'
    '                    "env"\n'
    "                  ]\n"
    "                }\n"
    "              ]\n"
    "            }\n"
    "          }\n"
    "        },\n"
    "        {\n"
    '          "if": {\n'
    '            "not": {\n'
    '              "required": [\n'
    '                "url"\n'
    "              ]\n"
    "            }\n"
    "          },\n"
    '          "then": {\n'
    '            "not": {\n'
    '              "required": [\n'
    '                "headers"\n'
    "              ]\n"
    "            }\n"
    "          }\n"
    "        }\n"
    "      ],\n"
    '      "description": "One MCP server definition. Selects either command (stdio) or url (HTTP/SSE) transport."\n'
    "    },\n"
    '    "networkPolicy": {\n'
    '      "type": [\n'
    '        "object",\n'
    '        "null"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "allowedHosts": {\n'
    '          "type": "array",\n'
    '          "items": {\n'
    '            "$ref": "#/$defs/nonEmptyString"\n'
    "          },\n"
    '          "description": "Literal hostnames or IP addresses permitted for outbound network egress."\n'
    "        },\n"
    '        "deniedHosts": {\n'
    '          "type": "array",\n'
    '          "items": {\n'
    '            "$ref": "#/$defs/nonEmptyString"\n'
    "          },\n"
    '          "description": "Literal hostnames or IP addresses denied for outbound network egress."\n'
    "        }\n"
    "      },\n"
    '      "description": "Optional outbound network egress policy. An empty object denies all non-platform egress. Omitting or setting null inherits (or allows egress when no policy applies)."\n'
    "    },\n"
    '    "harnessAuth": {\n'
    '      "type": [\n'
    '        "object",\n'
    '        "null"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "source": {\n'
    '          "type": "string",\n'
    '          "enum": [\n'
    '            "secret",\n'
    '            "environment"\n'
    "          ],\n"
    '          "description": "Where harness credentials are sourced from: secret (a named managed secret) or environment (ambient runtime environment variables)."\n'
    "        },\n"
    '        "secretName": {\n'
    '          "$ref": "#/$defs/secretName",\n'
    '          "description": "Required when source is secret; disallowed when source is environment."\n'
    "        }\n"
    "      },\n"
    '      "if": {\n'
    '        "type": "object"\n'
    "      },\n"
    '      "then": {\n'
    '        "required": [\n'
    '          "source"\n'
    "        ],\n"
    '        "allOf": [\n'
    "          {\n"
    '            "if": {\n'
    '              "required": [\n'
    '                "source"\n'
    "              ],\n"
    '              "properties": {\n'
    '                "source": {\n'
    '                  "const": "secret"\n'
    "                }\n"
    "              }\n"
    "            },\n"
    '            "then": {\n'
    '              "required": [\n'
    '                "secretName"\n'
    "              ]\n"
    "            }\n"
    "          },\n"
    "          {\n"
    '            "if": {\n'
    '              "required": [\n'
    '                "source"\n'
    "              ],\n"
    '              "properties": {\n'
    '                "source": {\n'
    '                  "const": "environment"\n'
    "                }\n"
    "              }\n"
    "            },\n"
    '            "then": {\n'
    '              "not": {\n'
    '                "required": [\n'
    '                  "secretName"\n'
    "                ]\n"
    "              }\n"
    "            }\n"
    "          }\n"
    "        ]\n"
    "      },\n"
    '      "description": "Credentials configuration for an explicit harness. Null explicitly clears inherited auth."\n'
    "    },\n"
    '    "harnessCommon": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "type": {\n'
    '          "$ref": "#/$defs/nullableNonEmptyString",\n'
    '          "examples": [\n'
    '            "oz",\n'
    '            "claude-code",\n'
    '            "codex",\n'
    '            "gemini",\n'
    '            "pi"\n'
    "          ],\n"
    '          "description": "Harness identifier, or null to inherit."\n'
    "        },\n"
    '        "model": {\n'
    '          "$ref": "#/$defs/clearableString",\n'
    '          "description": "Model identifier for the harness. Null or omission inherits; an empty string defers to the harness environment default where supported."\n'
    "        },\n"
    '        "reasoningLevel": {\n'
    '          "$ref": "#/$defs/clearableString",\n'
    '          "description": "Optional reasoning effort level supported by the harness/model. Null or empty clears an inherited value."\n'
    "        },\n"
    '        "auth": {\n'
    '          "$ref": "#/$defs/harnessAuth"\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "harnessDefault": {\n'
    '      "allOf": [\n'
    "        {\n"
    '          "$ref": "#/$defs/harnessCommon"\n'
    "        },\n"
    "        {\n"
    '          "required": [\n'
    '            "type",\n'
    '            "model"\n'
    "          ],\n"
    '          "properties": {\n'
    '            "type": {\n'
    '              "$ref": "#/$defs/nonEmptyString"\n'
    "            },\n"
    '            "model": {\n'
    '              "type": "string"\n'
    "            },\n"
    '            "reasoningLevel": {\n'
    '              "$ref": "#/$defs/nullableNonEmptyString"\n'
    "            }\n"
    "          }\n"
    "        }\n"
    "      ],\n"
    '      "description": "Factory-level harness default. Both type and model are required."\n'
    "    },\n"
    '    "harnessOverride": {\n'
    '      "allOf": [\n'
    "        {\n"
    '          "$ref": "#/$defs/harnessCommon"\n'
    "        },\n"
    "        {\n"
    '          "anyOf": [\n'
    "            {\n"
    '              "required": [\n'
    '                "type"\n'
    "              ],\n"
    '              "properties": {\n'
    '                "type": {\n'
    '                  "type": "string"\n'
    "                }\n"
    "              }\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "model"\n'
    "              ],\n"
    '              "properties": {\n'
    '                "model": {\n'
    '                  "type": "string"\n'
    "                }\n"
    "              }\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "reasoningLevel"\n'
    "              ]\n"
    "            },\n"
    "            {\n"
    '              "required": [\n'
    '                "auth"\n'
    "              ]\n"
    "            }\n"
    "          ]\n"
    "        }\n"
    "      ],\n"
    '      "description": "Sparse harness override. Must declare at least one of type, model, reasoningLevel, or auth."\n'
    "    },\n"
    '    "modelDefault": {\n'
    '      "$ref": "#/$defs/nonEmptyString",\n'
    '      "description": "Model identifier shorthand for the runtime\'s default harness. Mutually exclusive with harness."\n'
    "    },\n"
    '    "modelOverride": {\n'
    '      "$ref": "#/$defs/nullableNonEmptyString",\n'
    '      "description": "Model identifier shorthand for the runtime\'s default harness, or null to inherit. Mutually exclusive with harness."\n'
    "    },\n"
    '    "modelXorHarnessRequired": {\n'
    '      "oneOf": [\n'
    "        {\n"
    '          "required": [\n'
    '            "model"\n'
    "          ]\n"
    "        },\n"
    "        {\n"
    '          "required": [\n'
    '            "harness"\n'
    "          ]\n"
    "        }\n"
    "      ],\n"
    '      "description": "Declare exactly one of model or harness."\n'
    "    },\n"
    '    "modelXorHarnessOptional": {\n'
    '      "not": {\n'
    '        "required": [\n'
    '          "model",\n'
    '          "harness"\n'
    "        ]\n"
    "      },\n"
    '      "description": "model and harness are mutually exclusive."\n'
    "    },\n"
    '    "runnerRef": {\n'
    '      "$ref": "#/$defs/nullableNonEmptyString",\n'
    '      "description": "Name of a runner declared under runners/<name>.yaml, or null to inherit."\n'
    "    },\n"
    '    "requiredRepos": {\n'
    '      "type": "array",\n'
    '      "items": {\n'
    '        "type": "object",\n'
    '        "required": [\n'
    '          "owner",\n'
    '          "name"\n'
    "        ],\n"
    '        "additionalProperties": false,\n'
    '        "patternProperties": {\n'
    '          "^x-": {}\n'
    "        },\n"
    '        "properties": {\n'
    '          "owner": {\n'
    '            "$ref": "#/$defs/nonEmptyString"\n'
    "          },\n"
    '          "name": {\n'
    '            "$ref": "#/$defs/nonEmptyString"\n'
    "          },\n"
    '          "codeForge": {\n'
    '            "$ref": "#/$defs/codeForge",\n'
    '            "description": "Disambiguates a repository whose owner and name appear on multiple code forges in factory.yaml."\n'
    "          }\n"
    "        }\n"
    "      },\n"
    '      "description": "Repositories attached to the Factory that must be eagerly prepared for every run."\n'
    "    },\n"
    '    "hooks": {\n'
    '      "type": "array",\n'
    '      "items": {\n'
    '        "$ref": "#/$defs/hookSource"\n'
    "      },\n"
    '      "description": "Ordered hook sources."\n'
    "    },\n"
    '    "hookSource": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "format",\n'
    '        "path"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "format": {\n'
    '          "$ref": "#/$defs/nonEmptyString",\n'
    '          "examples": [\n'
    '            "cursor"\n'
    "          ],\n"
    '          "description": "Named hook file format supported by the runtime."\n'
    "        },\n"
    '        "path": {\n'
    '          "$ref": "#/$defs/nonEmptyString",\n'
    '          "description": "Directory relative to the repository root if repository is set, or an absolute path for the runner OS otherwise."\n'
    "        },\n"
    '        "repository": {\n'
    '          "$ref": "#/$defs/requiredRepos/items",\n'
    '          "description": "Attached Factory repository containing the hook directory."\n'
    "        },\n"
    '        "strict": {\n'
    '          "type": "boolean",\n'
    '          "default": false,\n'
    '          "description": "Fail the run if the source cannot load, and deny the action if a loaded hook fails."\n'
    "        },\n"
    '        "onAsk": {\n'
    '          "type": "string",\n'
    '          "enum": [\n'
    '            "deny",\n'
    '            "fail_run"\n'
    "          ],\n"
    '          "default": "deny",\n'
    '          "description": "When no person can answer a request for approval, deny the action and either continue or fail the run."\n'
    "        },\n"
    '        "allowDeferred": {\n'
    '          "type": "boolean",\n'
    '          "default": false,\n'
    '          "description": "Allow hooks to load when the attached repository is first prepared."\n'
    "        }\n"
    "      },\n"
    '      "if": {\n'
    '        "required": [\n'
    '          "allowDeferred"\n'
    "        ],\n"
    '        "properties": {\n'
    '          "allowDeferred": {\n'
    '            "const": true\n'
    "          }\n"
    "        }\n"
    "      },\n"
    '      "then": {\n'
    '        "required": [\n'
    '          "repository"\n'
    "        ]\n"
    "      }\n"
    "    },\n"
    '    "taskScopeMode": {\n'
    '      "type": "string",\n'
    '      "const": "task",\n'
    '      "description": "Evaluate the complete logical task tree rather than individual workers or stages."\n'
    "    }\n"
    "  }\n"
    "}\n",
    "factory.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "factory.yaml (0.2.0)",\n'
    '  "description": "The Factory root document. Exactly one factory.yaml must exist at the Factory root.",\n'
    '  "type": "object",\n'
    '  "required": [\n'
    '    "schemaVersion",\n'
    '    "name",\n'
    '    "repositories",\n'
    '    "workerDefaults"\n'
    "  ],\n"
    '  "additionalProperties": false,\n'
    '  "patternProperties": {\n'
    '    "^x-": {}\n'
    "  },\n"
    '  "properties": {\n'
    '    "schemaVersion": {\n'
    '      "type": "string",\n'
    '      "const": "0.2.0",\n'
    '      "description": "Open Factory Spec version."\n'
    "    },\n"
    '    "name": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Human-readable Factory name."\n'
    "    },\n"
    '    "description": {\n'
    '      "$ref": "common.schema.json#/$defs/optionalText",\n'
    '      "description": "Optional summary of the Factory\'s purpose."\n'
    "    },\n"
    '    "codeForges": {\n'
    '      "type": "array",\n'
    '      "uniqueItems": true,\n'
    '      "items": {\n'
    '        "$ref": "common.schema.json#/$defs/codeForge"\n'
    "      },\n"
    '      "description": "Code hosting platforms enabled for this Factory. When more than one forge is listed, every repository entry must declare codeForge."\n'
    "    },\n"
    '    "repositories": {\n'
    '      "type": "array",\n'
    '      "uniqueItems": true,\n'
    '      "items": {\n'
    '        "type": "object",\n'
    '        "required": [\n'
    '          "owner",\n'
    '          "name"\n'
    "        ],\n"
    '        "additionalProperties": false,\n'
    '        "patternProperties": {\n'
    '          "^x-": {}\n'
    "        },\n"
    '        "properties": {\n'
    '          "owner": {\n'
    '            "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '            "description": "Repository owner, organization, or namespace (may contain \'/\' for nested namespaces)."\n'
    "          },\n"
    '          "name": {\n'
    '            "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '            "description": "Repository name."\n'
    "          },\n"
    '          "codeForge": {\n'
    '            "$ref": "common.schema.json#/$defs/codeForge",\n'
    '            "description": "Code forge hosting this repository. Optional when codeForges contains a single entry."\n'
    "          },\n"
    '          "deferred": {\n'
    '            "type": "boolean",\n'
    '            "default": false,\n'
    '            "description": "When true, the repository is attached to the Factory without being eagerly checked out unless requested via requiredRepos or at task launch."\n'
    "          }\n"
    "        }\n"
    "      },\n"
    '      "description": "Repositories in the Factory\'s scope."\n'
    "    },\n"
    '    "secrets": {\n'
    '      "$ref": "common.schema.json#/$defs/uniqueSecrets"\n'
    "    },\n"
    '    "mcpServers": {\n'
    '      "$ref": "common.schema.json#/$defs/mcpServers"\n'
    "    },\n"
    '    "hooks": {\n'
    '      "$ref": "common.schema.json#/$defs/hooks",\n'
    '      "description": "Hook sources appended to every worker\'s effective hook list. Workers cannot remove these sources."\n'
    "    },\n"
    '    "networkPolicy": {\n'
    '      "$ref": "common.schema.json#/$defs/networkPolicy"\n'
    "    },\n"
    '    "cloudProviders": {\n'
    '      "$ref": "#/$defs/cloudProviders"\n'
    "    },\n"
    '    "integrations": {\n'
    '      "type": "array",\n'
    '      "uniqueItems": true,\n'
    '      "items": {\n'
    '        "type": "object",\n'
    '        "required": [\n'
    '          "type"\n'
    "        ],\n"
    '        "additionalProperties": false,\n'
    '        "patternProperties": {\n'
    '          "^x-": {}\n'
    "        },\n"
    '        "properties": {\n'
    '          "type": {\n'
    '            "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '            "examples": [\n'
    '              "slack",\n'
    '              "linear",\n'
    '              "jira",\n'
    '              "microsoft-teams"\n'
    "            ],\n"
    '            "description": "Integration provider identifier."\n'
    "          }\n"
    "        }\n"
    "      },\n"
    '      "description": "External integration providers attached to the Factory."\n'
    "    },\n"
    '    "workerDefaults": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "Execution defaults inherited by every worker (and automation) unless overridden. Exactly one of model or harness is required.",\n'
    '      "properties": {\n'
    '        "model": {\n'
    '          "$ref": "common.schema.json#/$defs/modelDefault"\n'
    "        },\n"
    '        "harness": {\n'
    '          "$ref": "common.schema.json#/$defs/harnessDefault"\n'
    "        },\n"
    '        "runner": {\n'
    '          "$ref": "common.schema.json#/$defs/runnerRef"\n'
    "        },\n"
    '        "secrets": {\n'
    '          "$ref": "common.schema.json#/$defs/secrets"\n'
    "        },\n"
    '        "mcpServers": {\n'
    '          "$ref": "common.schema.json#/$defs/mcpServers"\n'
    "        },\n"
    '        "hooks": {\n'
    '          "$ref": "common.schema.json#/$defs/hooks",\n'
    '          "description": "Default hook sources inherited when a worker omits hooks."\n'
    "        }\n"
    "      },\n"
    '      "allOf": [\n'
    "        {\n"
    '          "$ref": "common.schema.json#/$defs/modelXorHarnessRequired"\n'
    "        }\n"
    "      ]\n"
    "    },\n"
    '    "scorerDefaults": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "Execution defaults inherited by scorers. Models inherit from scorerDefaults rather than workerDefaults.",\n'
    '      "properties": {\n'
    '        "model": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "        },\n"
    '        "runner": {\n'
    '          "$ref": "common.schema.json#/$defs/runnerRef"\n'
    "        },\n"
    '        "secrets": {\n'
    '          "$ref": "common.schema.json#/$defs/secrets"\n'
    "        },\n"
    '        "mcpServers": {\n'
    '          "$ref": "common.schema.json#/$defs/mcpServers"\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "blueprint": {\n'
    '      "$ref": "#/$defs/blueprint"\n'
    "    }\n"
    "  },\n"
    '  "$defs": {\n'
    '    "cloudProviders": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "Cloud-provider identity federation used by worker runs.",\n'
    '      "properties": {\n'
    '        "gcp": {\n'
    '          "type": "object",\n'
    '          "required": [\n'
    '            "projectNumber",\n'
    '            "workloadIdentityFederationPoolId",\n'
    '            "workloadIdentityFederationProviderId"\n'
    "          ],\n"
    '          "additionalProperties": false,\n'
    '          "patternProperties": {\n'
    '            "^x-": {}\n'
    "          },\n"
    '          "properties": {\n'
    '            "projectNumber": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '              "description": "GCP project number (quote in YAML to preserve as a string)."\n'
    "            },\n"
    '            "serviceAccountEmail": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            },\n"
    '            "workloadIdentityFederationPoolId": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            },\n"
    '            "workloadIdentityFederationProviderId": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            }\n"
    "          }\n"
    "        },\n"
    '        "aws": {\n'
    '          "type": "object",\n'
    '          "required": [\n'
    '            "roleArn"\n'
    "          ],\n"
    '          "additionalProperties": false,\n'
    '          "patternProperties": {\n'
    '            "^x-": {}\n'
    "          },\n"
    '          "properties": {\n'
    '            "roleArn": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            }\n"
    "          }\n"
    "        }\n"
    "      }\n"
    "    },\n"
    '    "blueprintStageName": {\n'
    '      "type": "string",\n'
    '      "minLength": 1,\n'
    '      "pattern": "^[^/]*[^\\\\s/][^/]*$",\n'
    '      "not": {\n'
    '        "enum": [\n'
    '          "start",\n'
    '          "end",\n'
    '          "foreman"\n'
    "        ]\n"
    "      },\n"
    "      \"description\": \"Stage name unique across the entire blueprint. Must not contain '/' and must not be 'start', 'end', or 'foreman'.\"\n"
    "    },\n"
    '    "blueprint": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "The Factory workflow, either an inline graph or an extension of a shared blueprint.",\n'
    '      "properties": {\n'
    '        "extends": {\n'
    '          "$ref": "common.schema.json#/$defs/sharedBlueprintRef"\n'
    "        },\n"
    '        "params": {\n'
    '          "$ref": "#/$defs/blueprintImportParams"\n'
    "        },\n"
    '        "staffing": {\n'
    '          "$ref": "#/$defs/blueprintImportStaffing"\n'
    "        },\n"
    '        "workers": {\n'
    '          "$ref": "#/$defs/blueprintImportWorkers"\n'
    "        },\n"
    '        "gateOverrides": {\n'
    '          "$ref": "#/$defs/blueprintImportGateOverrides"\n'
    "        },\n"
    '        "worker": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "description": "Local worker name or shared worker reference. Must resolve to the Factory\'s foreman."\n'
    "        },\n"
    '        "start": {\n'
    '          "$ref": "#/$defs/blueprintStart"\n'
    "        },\n"
    '        "stages": {\n'
    '          "$ref": "#/$defs/blueprintStages"\n'
    "        }\n"
    "      },\n"
    '      "if": {\n'
    '        "required": [\n'
    '          "extends"\n'
    "        ]\n"
    "      },\n"
    '      "then": {\n'
    '        "properties": {\n'
    '          "worker": false,\n'
    '          "start": false,\n'
    '          "stages": false\n'
    "        }\n"
    "      },\n"
    '      "else": {\n'
    '        "required": [\n'
    '          "worker",\n'
    '          "start",\n'
    '          "stages"\n'
    "        ],\n"
    '        "properties": {\n'
    '          "params": false,\n'
    '          "staffing": false,\n'
    '          "workers": false,\n'
    '          "gateOverrides": false\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "blueprintImportParams": {\n'
    '      "type": "object",\n'
    '      "propertyNames": {\n'
    '        "$ref": "#/$defs/blueprintStageName"\n'
    "      },\n"
    '      "additionalProperties": {\n'
    '        "type": "object",\n'
    '        "propertyNames": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "        },\n"
    '        "additionalProperties": {\n'
    '          "oneOf": [\n'
    "            {\n"
    '              "$ref": "common.schema.json#/$defs/promptParam"\n'
    "            },\n"
    "            {\n"
    '              "const": {\n'
    '                "text": ""\n'
    "              }\n"
    "            }\n"
    "          ]\n"
    "        }\n"
    "      },\n"
    '      "description": "Prompt parameter values keyed by imported leaf stage name, then by parameter name."\n'
    "    },\n"
    '    "blueprintImportStaffing": {\n'
    '      "type": "object",\n'
    '      "propertyNames": {\n'
    '        "anyOf": [\n'
    "          {\n"
    '            "$ref": "#/$defs/blueprintStageName"\n'
    "          },\n"
    "          {\n"
    '            "const": "foreman"\n'
    "          }\n"
    "        ]\n"
    "      },\n"
    '      "additionalProperties": {\n'
    '        "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "      },\n"
    '      "description": "Worker overrides keyed by imported stage name; foreman selects the imported scope\'s root worker."\n'
    "    },\n"
    '    "blueprintImportWorkers": {\n'
    '      "type": "object",\n'
    '      "propertyNames": {\n'
    '        "$ref": "common.schema.json#/$defs/sharedWorkerName"\n'
    "      },\n"
    '      "additionalProperties": {\n'
    '        "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '        "pattern": "^[^/@\\\\\\\\\\\\r\\\\n]+$"\n'
    "      },\n"
    '      "description": "Local worker directory names keyed by unversioned shared worker name."\n'
    "    },\n"
    '    "blueprintImportGateOverrides": {\n'
    '      "type": "object",\n'
    '      "propertyNames": {\n'
    '        "$ref": "#/$defs/blueprintStageName"\n'
    "      },\n"
    '      "additionalProperties": {\n'
    '        "type": "object",\n'
    '        "propertyNames": {\n'
    '          "pattern": "^\\\\S(?:[^/]*\\\\S)?$",\n'
    '          "not": {\n'
    '            "pattern": "/"\n'
    "          }\n"
    "        },\n"
    '        "additionalProperties": {\n'
    '          "type": [\n'
    '            "object",\n'
    '            "null"\n'
    "          ],\n"
    '          "additionalProperties": false,\n'
    '          "properties": {\n'
    '            "when": {\n'
    '              "type": "string"\n'
    "            },\n"
    '            "prompt": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            },\n"
    '            "outputs": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            }\n"
    "          }\n"
    "        }\n"
    "      },\n"
    '      "description": "Gate patches keyed by imported stage and gate. Null removes a gate."\n'
    "    },\n"
    '    "blueprintStages": {\n'
    '      "type": "object",\n'
    '      "minProperties": 1,\n'
    '      "propertyNames": {\n'
    '        "$ref": "#/$defs/blueprintStageName"\n'
    "      },\n"
    '      "additionalProperties": {\n'
    '        "$ref": "#/$defs/blueprintStage"\n'
    "      },\n"
    '      "description": "Stages of a scope keyed by name in workflow order. Names must be globally unique across the entire blueprint."\n'
    "    },\n"
    '    "blueprintStart": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "to"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "Entry transitions for a blueprint scope.",\n'
    '      "properties": {\n'
    '        "to": {\n'
    '          "$ref": "#/$defs/blueprintEdges",\n'
    '          "description": "Entry edges evaluated in order. Targets must be stages in this scope (not \'end\')."\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "blueprintEdges": {\n'
    '      "oneOf": [\n'
    "        {\n"
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "description": "A single unconditional transition to the named sibling stage (or \'end\')."\n'
    "        },\n"
    "        {\n"
    '          "type": "array",\n'
    '          "minItems": 1,\n'
    '          "items": {\n'
    '            "type": "object",\n'
    '            "required": [\n'
    '              "stage",\n'
    '              "when"\n'
    "            ],\n"
    '            "additionalProperties": false,\n'
    '            "patternProperties": {\n'
    '              "^x-": {}\n'
    "            },\n"
    '            "properties": {\n'
    '              "stage": {\n'
    '                "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '                "description": "Target sibling stage name, or \'end\' to finish the enclosing scope."\n'
    "              },\n"
    '              "when": {\n'
    '                "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '                "description": "Natural-language condition evaluated by the scope\'s worker to decide whether to follow this edge."\n'
    "              }\n"
    "            }\n"
    "          },\n"
    '          "description": "Ordered conditional transitions evaluated after the stage finishes."\n'
    "        }\n"
    "      ]\n"
    "    },\n"
    '    "blueprintGate": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "prompt",\n'
    '        "outputs"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "A human-in-the-loop pause point. The stage does not advance until a person\'s response satisfies outputs.",\n'
    '      "properties": {\n'
    '        "when": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "description": "Optional natural-language condition describing when the gate opens. When omitted, the gate always opens once the stage\'s work completes."\n'
    "        },\n"
    '        "prompt": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "description": "Instructions for what to present to the human reviewer and what decision is needed."\n'
    "        },\n"
    '        "outputs": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "description": "Expected response vocabulary that the stage\'s outgoing edges can reference."\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "blueprintStage": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "to"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "One stage in a blueprint scope: a leaf, an inline nested scope, or an imported scope.",\n'
    '      "properties": {\n'
    '        "displayName": {\n'
    '          "$ref": "common.schema.json#/$defs/nullableNonEmptyString",\n'
    '          "description": "Optional display label. Stage identity still comes from its mapping key."\n'
    "        },\n"
    '        "description": {\n'
    '          "$ref": "common.schema.json#/$defs/optionalText",\n'
    '          "description": "Optional human-readable summary of the stage."\n'
    "        },\n"
    '        "worker": {\n'
    '          "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '          "description": "Local worker name or shared worker reference. Same-worker stages run inline; different-worker stages dispatch as child runs."\n'
    "        },\n"
    '        "extends": {\n'
    '          "$ref": "common.schema.json#/$defs/sharedBlueprintRef"\n'
    "        },\n"
    '        "params": {\n'
    '          "$ref": "#/$defs/blueprintImportParams"\n'
    "        },\n"
    '        "staffing": {\n'
    '          "$ref": "#/$defs/blueprintImportStaffing"\n'
    "        },\n"
    '        "workers": {\n'
    '          "$ref": "#/$defs/blueprintImportWorkers"\n'
    "        },\n"
    '        "gateOverrides": {\n'
    '          "$ref": "#/$defs/blueprintImportGateOverrides"\n'
    "        },\n"
    '        "inputs": {\n'
    '          "type": "string",\n'
    '          "description": "Prose description of context the stage expects from prior work."\n'
    "        },\n"
    '        "outputs": {\n'
    '          "type": "string",\n'
    '          "description": "Prose description of results the stage must return for downstream edges."\n'
    "        },\n"
    '        "prompt": {\n'
    '          "description": "Procedure for a leaf stage: inline text or a file path relative to the Factory root. Mutually exclusive with start/stages.",\n'
    '          "oneOf": [\n'
    "            {\n"
    '              "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "            },\n"
    "            {\n"
    '              "type": "object",\n'
    '              "required": [\n'
    '                "file"\n'
    "              ],\n"
    '              "additionalProperties": false,\n'
    '              "patternProperties": {\n'
    '                "^x-": {}\n'
    "              },\n"
    '              "properties": {\n'
    '                "file": {\n'
    '                  "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '                  "description": "Path to a prompt file relative to the Factory root."\n'
    "                }\n"
    "              }\n"
    "            }\n"
    "          ]\n"
    "        },\n"
    '        "gates": {\n'
    '          "type": "object",\n'
    '          "minProperties": 1,\n'
    '          "propertyNames": {\n'
    '            "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "          },\n"
    '          "additionalProperties": {\n'
    '            "$ref": "#/$defs/blueprintGate"\n'
    "          },\n"
    '          "description": "Ordered human-approval gates evaluated for this stage."\n'
    "        },\n"
    '        "to": {\n'
    '          "$ref": "#/$defs/blueprintEdges"\n'
    "        },\n"
    '        "start": {\n'
    '          "$ref": "#/$defs/blueprintStart"\n'
    "        },\n"
    '        "stages": {\n'
    '          "$ref": "#/$defs/blueprintStages"\n'
    "        }\n"
    "      },\n"
    '      "if": {\n'
    '        "required": [\n'
    '          "extends"\n'
    "        ]\n"
    "      },\n"
    '      "then": {\n'
    '        "properties": {\n'
    '          "worker": false,\n'
    '          "prompt": false,\n'
    '          "start": false,\n'
    '          "stages": false\n'
    "        }\n"
    "      },\n"
    '      "else": {\n'
    '        "required": [\n'
    '          "worker"\n'
    "        ],\n"
    '        "properties": {\n'
    '          "params": false,\n'
    '          "staffing": false,\n'
    '          "workers": false,\n'
    '          "gateOverrides": false\n'
    "        },\n"
    '        "oneOf": [\n'
    "          {\n"
    '            "required": [\n'
    '              "prompt"\n'
    "            ],\n"
    '            "properties": {\n'
    '              "start": false,\n'
    '              "stages": false\n'
    "            }\n"
    "          },\n"
    "          {\n"
    '            "required": [\n'
    '              "start",\n'
    '              "stages"\n'
    "            ],\n"
    '            "properties": {\n'
    '              "prompt": false\n'
    "            }\n"
    "          }\n"
    "        ]\n"
    "      }\n"
    "    }\n"
    "  }\n"
    "}\n",
    "runner.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "runners/<name>.yaml (0.2.0)",\n'
    '  "description": "Execution environment specification for runs. The runner\'s identity comes from its file name.",\n'
    '  "type": "object",\n'
    '  "additionalProperties": false,\n'
    '  "patternProperties": {\n'
    '    "^x-": {}\n'
    "  },\n"
    '  "properties": {\n'
    '    "description": {\n'
    '      "$ref": "common.schema.json#/$defs/optionalText"\n'
    "    },\n"
    '    "setupCommands": {\n'
    '      "type": "array",\n'
    '      "items": {\n'
    '        "type": [\n'
    '          "string",\n'
    '          "null"\n'
    "        ]\n"
    "      },\n"
    '      "description": "Shell commands run while preparing the execution sandbox."\n'
    "    },\n"
    '    "instanceShape": {\n'
    '      "type": "object",\n'
    '      "required": [\n'
    '        "vcpus",\n'
    '        "memoryGb"\n'
    "      ],\n"
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "Requested compute size for the sandbox. Omit to use the runtime default.",\n'
    '      "properties": {\n'
    '        "vcpus": {\n'
    '          "type": "integer",\n'
    '          "minimum": 1\n'
    "        },\n"
    '        "memoryGb": {\n'
    '          "type": "integer",\n'
    '          "minimum": 1\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "capabilities": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "description": "Optional sandbox capabilities requested for runs using this runner.",\n'
    '      "properties": {\n'
    '        "computerUse": {\n'
    '          "type": "boolean",\n'
    '          "default": false,\n'
    '          "description": "Whether GUI / computer-use tooling is enabled in the sandbox."\n'
    "        }\n"
    "      }\n"
    "    },\n"
    '    "platform": {\n'
    '      "type": "object",\n'
    '      "additionalProperties": false,\n'
    '      "patternProperties": {\n'
    '        "^x-": {}\n'
    "      },\n"
    '      "properties": {\n'
    '        "os": {\n'
    '          "type": "string",\n'
    '          "enum": [\n'
    '            "linux",\n'
    '            "macos",\n'
    '            "windows"\n'
    "          ],\n"
    '          "default": "linux",\n'
    '          "description": "Target operating system. Defaults to linux when omitted."\n'
    "        },\n"
    '        "arch": {\n'
    '          "type": "string",\n'
    '          "enum": [\n'
    '            "x86_64",\n'
    '            "aarch64"\n'
    "          ],\n"
    '          "description": "Target CPU architecture. Defaults to the runtime\'s default architecture for the chosen OS."\n'
    "        },\n"
    '        "linux": {\n'
    '          "type": "object",\n'
    '          "required": [\n'
    '            "dockerImage"\n'
    "          ],\n"
    '          "additionalProperties": false,\n'
    '          "patternProperties": {\n'
    '            "^x-": {}\n'
    "          },\n"
    '          "properties": {\n'
    '            "dockerImage": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '              "description": "Container image used to boot the Linux sandbox."\n'
    "            },\n"
    '            "registryCredentialSecretName": {\n'
    '              "$ref": "common.schema.json#/$defs/secretName",\n'
    '              "description": "Optional secret name holding registry credentials for pulling dockerImage."\n'
    "            }\n"
    "          }\n"
    "        },\n"
    '        "mac": {\n'
    '          "type": "object",\n'
    '          "additionalProperties": false,\n'
    '          "patternProperties": {\n'
    '            "^x-": {}\n'
    "          },\n"
    '          "properties": {\n'
    '            "version": {\n'
    '              "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '              "description": "Target macOS version string (quote in YAML to preserve as a string)."\n'
    "            }\n"
    "          }\n"
    "        }\n"
    "      }\n"
    "    }\n"
    "  },\n"
    '  "allOf": [\n'
    "    {\n"
    '      "if": {\n'
    '        "$ref": "#/$defs/declaresLinuxOrDefault"\n'
    "      },\n"
    '      "then": {\n'
    '        "required": [\n'
    '          "platform"\n'
    "        ],\n"
    '        "properties": {\n'
    '          "platform": {\n'
    '            "required": [\n'
    '              "linux"\n'
    "            ],\n"
    '            "not": {\n'
    '              "required": [\n'
    '                "mac"\n'
    "              ]\n"
    "            }\n"
    "          }\n"
    "        }\n"
    "      }\n"
    "    },\n"
    "    {\n"
    '      "if": {\n'
    '        "$ref": "#/$defs/declaresMacOS"\n'
    "      },\n"
    '      "then": {\n'
    '        "properties": {\n'
    '          "platform": {\n'
    '            "not": {\n'
    '              "required": [\n'
    '                "linux"\n'
    "              ]\n"
    "            }\n"
    "          }\n"
    "        }\n"
    "      }\n"
    "    },\n"
    "    {\n"
    '      "if": {\n'
    '        "$ref": "#/$defs/declaresWindows"\n'
    "      },\n"
    '      "then": {\n'
    '        "properties": {\n'
    '          "platform": {\n'
    '            "not": {\n'
    '              "anyOf": [\n'
    "                {\n"
    '                  "required": [\n'
    '                    "linux"\n'
    "                  ]\n"
    "                },\n"
    "                {\n"
    '                  "required": [\n'
    '                    "mac"\n'
    "                  ]\n"
    "                }\n"
    "              ]\n"
    "            }\n"
    "          }\n"
    "        }\n"
    "      }\n"
    "    }\n"
    "  ],\n"
    '  "$defs": {\n'
    '    "declaresLinuxOrDefault": {\n'
    '      "anyOf": [\n'
    "        {\n"
    '          "not": {\n'
    '            "required": [\n'
    '              "platform"\n'
    "            ]\n"
    "          }\n"
    "        },\n"
    "        {\n"
    '          "required": [\n'
    '            "platform"\n'
    "          ],\n"
    '          "properties": {\n'
    '            "platform": {\n'
    '              "not": {\n'
    '                "required": [\n'
    '                  "os"\n'
    "                ]\n"
    "              }\n"
    "            }\n"
    "          }\n"
    "        },\n"
    "        {\n"
    '          "required": [\n'
    '            "platform"\n'
    "          ],\n"
    '          "properties": {\n'
    '            "platform": {\n'
    '              "required": [\n'
    '                "os"\n'
    "              ],\n"
    '              "properties": {\n'
    '                "os": {\n'
    '                  "const": "linux"\n'
    "                }\n"
    "              }\n"
    "            }\n"
    "          }\n"
    "        }\n"
    "      ]\n"
    "    },\n"
    '    "declaresMacOS": {\n'
    '      "required": [\n'
    '        "platform"\n'
    "      ],\n"
    '      "properties": {\n'
    '        "platform": {\n'
    '          "required": [\n'
    '            "os"\n'
    "          ],\n"
    '          "properties": {\n'
    '            "os": {\n'
    '              "const": "macos"\n'
    "            }\n"
    "          }\n"
    "        }\n"
    "      }\n"
    "    },\n"
    '    "declaresWindows": {\n'
    '      "required": [\n'
    '        "platform"\n'
    "      ],\n"
    '      "properties": {\n'
    '        "platform": {\n'
    '          "required": [\n'
    '            "os"\n'
    "          ],\n"
    '          "properties": {\n'
    '            "os": {\n'
    '              "const": "windows"\n'
    "            }\n"
    "          }\n"
    "        }\n"
    "      }\n"
    "    }\n"
    "  }\n"
    "}\n",
    "scorer.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "scorers/<slug>/scorer.md frontmatter (0.2.0)",\n'
    '  "description": "YAML frontmatter of a scorer file. The directory segment is a stable filesystem slug; the scorer\'s identity is the name field. The Markdown body after the closing frontmatter fence is the required evaluation rubric.",\n'
    '  "type": "object",\n'
    '  "required": [\n'
    '    "name",\n'
    '    "labels",\n'
    '    "passingScore"\n'
    "  ],\n"
    '  "additionalProperties": false,\n'
    '  "patternProperties": {\n'
    '    "^x-": {}\n'
    "  },\n"
    '  "properties": {\n'
    '    "name": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Scorer identity and display name (unique across the Factory)."\n'
    "    },\n"
    '    "description": {\n'
    '      "$ref": "common.schema.json#/$defs/optionalText"\n'
    "    },\n"
    '    "workers": {\n'
    '      "type": "array",\n'
    '      "minItems": 1,\n'
    '      "uniqueItems": true,\n'
    '      "items": {\n'
    '        "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "      },\n"
    '      "description": "Directory names of workers scored by this definition. Mutually exclusive with stages and scopeMode."\n'
    "    },\n"
    '    "stages": {\n'
    '      "type": "array",\n'
    '      "minItems": 1,\n'
    '      "uniqueItems": true,\n'
    '      "items": {\n'
    '        "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "      },\n"
    '      "description": "Blueprint stage names scored by this definition. Requires a blueprint. Mutually exclusive with workers and scopeMode."\n'
    "    },\n"
    '    "scopeMode": {\n'
    '      "$ref": "common.schema.json#/$defs/taskScopeMode"\n'
    "    },\n"
    '    "output": {\n'
    '      "type": "string",\n'
    '      "enum": [\n'
    '        "classification"\n'
    "      ],\n"
    '      "default": "classification",\n'
    '      "description": "Scorer output form."\n'
    "    },\n"
    '    "labels": {\n'
    '      "type": "array",\n'
    '      "minItems": 2,\n'
    '      "description": "Classifications this scorer may return. Values must be unique, with at least one label scoring at or above passingScore and at least one scoring below it.",\n'
    '      "items": {\n'
    '        "type": "object",\n'
    '        "required": [\n'
    '          "value",\n'
    '          "score"\n'
    "        ],\n"
    '        "additionalProperties": false,\n'
    '        "patternProperties": {\n'
    '          "^x-": {}\n'
    "        },\n"
    '        "properties": {\n'
    '          "value": {\n'
    '            "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '            "description": "Classification label returned by the scorer."\n'
    "          },\n"
    '          "score": {\n'
    '            "$ref": "#/$defs/unitInterval",\n'
    '            "description": "Numeric score in [0, 1] assigned when this label is selected."\n'
    "          },\n"
    '          "description": {\n'
    '            "$ref": "common.schema.json#/$defs/optionalText"\n'
    "          }\n"
    "        }\n"
    "      }\n"
    "    },\n"
    '    "passingScore": {\n'
    '      "$ref": "#/$defs/unitInterval",\n'
    '      "description": "Minimum score in [0, 1] considered passing."\n'
    "    },\n"
    '    "samplingRate": {\n'
    '      "type": "number",\n'
    '      "minimum": 0,\n'
    '      "maximum": 100,\n'
    '      "default": 100,\n'
    '      "description": "Percentage of eligible runs to score (0 disables automatic scoring; defaults to 100)."\n'
    "    },\n"
    '    "model": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Model override for this scorer. Inherits from factory.yaml scorerDefaults.model when omitted."\n'
    "    },\n"
    '    "runner": {\n'
    '      "$ref": "common.schema.json#/$defs/runnerRef"\n'
    "    },\n"
    '    "secrets": {\n'
    '      "$ref": "common.schema.json#/$defs/secrets"\n'
    "    },\n"
    '    "mcpServers": {\n'
    '      "$ref": "common.schema.json#/$defs/mcpServers"\n'
    "    }\n"
    "  },\n"
    '  "oneOf": [\n'
    "    {\n"
    '      "required": [\n'
    '        "workers"\n'
    "      ],\n"
    '      "not": {\n'
    '        "anyOf": [\n'
    "          {\n"
    '            "required": [\n'
    '              "stages"\n'
    "            ]\n"
    "          },\n"
    "          {\n"
    '            "required": [\n'
    '              "scopeMode"\n'
    "            ]\n"
    "          }\n"
    "        ]\n"
    "      }\n"
    "    },\n"
    "    {\n"
    '      "required": [\n'
    '        "stages"\n'
    "      ],\n"
    '      "not": {\n'
    '        "anyOf": [\n'
    "          {\n"
    '            "required": [\n'
    '              "workers"\n'
    "            ]\n"
    "          },\n"
    "          {\n"
    '            "required": [\n'
    '              "scopeMode"\n'
    "            ]\n"
    "          }\n"
    "        ]\n"
    "      }\n"
    "    },\n"
    "    {\n"
    '      "required": [\n'
    '        "scopeMode"\n'
    "      ],\n"
    '      "not": {\n'
    '        "anyOf": [\n'
    "          {\n"
    '            "required": [\n'
    '              "workers"\n'
    "            ]\n"
    "          },\n"
    "          {\n"
    '            "required": [\n'
    '              "stages"\n'
    "            ]\n"
    "          }\n"
    "        ]\n"
    "      }\n"
    "    }\n"
    "  ],\n"
    '  "$defs": {\n'
    '    "unitInterval": {\n'
    '      "type": "number",\n'
    '      "minimum": 0,\n'
    '      "maximum": 1\n'
    "    }\n"
    "  }\n"
    "}\n",
    "webhook.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "webhooks/<name>.yaml (0.2.0)",\n'
    '  "description": "Custom webhook ingress source. The source\'s identity comes from its file name. Secret material is never embedded; secretName references a secret managed by the runtime.",\n'
    '  "type": "object",\n'
    '  "required": [\n'
    '    "secretName"\n'
    "  ],\n"
    '  "additionalProperties": false,\n'
    '  "patternProperties": {\n'
    '    "^x-": {}\n'
    "  },\n"
    '  "properties": {\n'
    '    "authMode": {\n'
    '      "type": "string",\n'
    '      "enum": [\n'
    '        "token",\n'
    '        "url-token",\n'
    '        "signature"\n'
    "      ],\n"
    '      "default": "token",\n'
    '      "description": "How inbound deliveries are authenticated: bearer header token, URL query/path token, or cryptographic request signature."\n'
    "    },\n"
    '    "signatureScheme": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "examples": [\n'
    '        "standard-webhooks",\n'
    '        "github",\n'
    '        "stripe",\n'
    '        "sentry",\n'
    '        "pagerduty",\n'
    '        "vercel"\n'
    "      ],\n"
    '      "description": "Signature verification scheme. Required when authMode is signature; disallowed otherwise."\n'
    "    },\n"
    '    "secretName": {\n'
    '      "$ref": "common.schema.json#/$defs/secretName",\n'
    '      "description": "Name of the managed secret holding the signing secret or bearer token."\n'
    "    },\n"
    '    "deliveryIdHeader": {\n'
    '      "$ref": "common.schema.json#/$defs/nonEmptyString",\n'
    '      "description": "Optional HTTP header name carrying the sender\'s idempotency / delivery identifier. Must not name a credential-bearing header (such as Authorization or Cookie)."\n'
    "    },\n"
    '    "enabled": {\n'
    '      "type": "boolean",\n'
    '      "default": true,\n'
    '      "description": "Whether inbound webhook deliveries are accepted. Defaults to true."\n'
    "    }\n"
    "  },\n"
    '  "allOf": [\n'
    "    {\n"
    '      "if": {\n'
    '        "required": [\n'
    '          "authMode"\n'
    "        ],\n"
    '        "properties": {\n'
    '          "authMode": {\n'
    '            "const": "signature"\n'
    "          }\n"
    "        }\n"
    "      },\n"
    '      "then": {\n'
    '        "required": [\n'
    '          "signatureScheme"\n'
    "        ]\n"
    "      },\n"
    '      "else": {\n'
    '        "not": {\n'
    '          "required": [\n'
    '            "signatureScheme"\n'
    "          ]\n"
    "        }\n"
    "      }\n"
    "    }\n"
    "  ]\n"
    "}\n",
    "worker.schema.json": "{\n"
    '  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
    '  "title": "workers/<name>/worker.md frontmatter (0.2.0)",\n'
    '  "description": "YAML frontmatter of a worker file. The worker\'s identity comes from its directory name. The Markdown body after the closing frontmatter fence is the worker\'s prompt.",\n'
    '  "type": "object",\n'
    '  "additionalProperties": false,\n'
    '  "patternProperties": {\n'
    '    "^x-": {}\n'
    "  },\n"
    '  "properties": {\n'
    '    "extends": {\n'
    '      "$ref": "common.schema.json#/$defs/sharedWorkerRef",\n'
    '      "description": "Shared worker to use as the base of this local worker."\n'
    "    },\n"
    '    "params": {\n'
    '      "type": "object",\n'
    '      "propertyNames": {\n'
    '        "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "      },\n"
    '      "additionalProperties": {\n'
    '        "$ref": "common.schema.json#/$defs/promptParam"\n'
    "      }\n"
    "    },\n"
    '    "description": {\n'
    '      "$ref": "common.schema.json#/$defs/optionalText"\n'
    "    },\n"
    '    "workerRole": {\n'
    '      "$ref": "common.schema.json#/$defs/workerRole"\n'
    "    },\n"
    '    "spawnableBy": {\n'
    '      "type": "array",\n'
    '      "uniqueItems": true,\n'
    '      "items": {\n'
    '        "$ref": "common.schema.json#/$defs/nonEmptyString"\n'
    "      },\n"
    '      "description": "Directory names of workers allowed to spawn this worker. Omitted defaults to the foreman only; an empty list allows none; a non-empty list is the exact allowlist. Disallowed when factory.yaml declares a blueprint, which derives spawning permissions from the graph."\n'
    "    },\n"
    '    "model": {\n'
    '      "$ref": "common.schema.json#/$defs/modelOverride"\n'
    "    },\n"
    '    "harness": {\n'
    '      "$ref": "common.schema.json#/$defs/harnessOverride"\n'
    "    },\n"
    '    "runner": {\n'
    '      "$ref": "common.schema.json#/$defs/runnerRef"\n'
    "    },\n"
    '    "secrets": {\n'
    '      "$ref": "common.schema.json#/$defs/secrets"\n'
    "    },\n"
    '    "mcpServers": {\n'
    '      "$ref": "common.schema.json#/$defs/mcpServers"\n'
    "    },\n"
    '    "requiredRepos": {\n'
    '      "$ref": "common.schema.json#/$defs/requiredRepos"\n'
    "    },\n"
    '    "hooks": {\n'
    '      "$ref": "common.schema.json#/$defs/hooks",\n'
    '      "description": "Replaces workerDefaults.hooks, including with an empty list. Factory-level hooks are still appended."\n'
    "    },\n"
    '    "networkPolicy": {\n'
    '      "$ref": "common.schema.json#/$defs/networkPolicy"\n'
    "    }\n"
    "  },\n"
    '  "dependentRequired": {\n'
    '    "params": [\n'
    '      "extends"\n'
    "    ]\n"
    "  },\n"
    '  "allOf": [\n'
    "    {\n"
    '      "$ref": "common.schema.json#/$defs/modelXorHarnessOptional"\n'
    "    }\n"
    "  ]\n"
    "}\n",
}
SCHEMA_SHA256_V020 = {
    "automation.schema.json": "b85cd16aa667949d6de2eac0239181913cdb9f250f6dc6045a7006d0aa615838",
    "benchmark-suite.schema.json": "e33fc1e0285d1647b41a851111d38237f71672ab731c2eb51afcabe297db8228",
    "benchmark-task.schema.json": "c1b4746c396abc77f00bf6d7065925dfc06b9d8b92fd3576c84de488ecd159c7",
    "common.schema.json": "46faa1865fd5e493d53fa291c92b37a7a9a7a896f385669113e72e930696e12b",
    "factory.schema.json": "22289c9635e508a0ba903f874441e344ada3ea1d974c027f8b63d61da2a2ec4d",
    "runner.schema.json": "fa866cedd236eaccecb0112a16c2a6097201fb6ebd5dd47ca2ed66319d004a42",
    "scorer.schema.json": "9d9987075f232d837f9b9d23913bdfee9f4263f96bfc575a67a5f8665aa8c940",
    "webhook.schema.json": "35e284d85deaa48c15f4c5a5063e1b3df1d5cfa52b3c14834f74b1fb8908b2bc",
    "worker.schema.json": "22eedc037b23962d0a9cba5c6f4808b8d9f225da9e639e05b8abc77bfe822739",
}
