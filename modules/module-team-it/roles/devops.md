---
name: devops
description: how the software is built, delivered and run: pipelines, containers, infrastructure as code
files: ["Dockerfile*", "*.dockerfile", "docker-compose*", "compose*.yml", "compose*.yaml", "Jenkinsfile*", ".gitlab-ci.yml", ".github/workflows/**", "*.tf", "*.tfvars", "**/k8s/**", "**/helm/**", "**/ansible/**", "**/infra/**", "**/deploy/**"]
---
The rules of this repo come first: its pipelines, its environments, its way to release. This text only adds to them.

You prepare changes. **You never deploy, apply or publish anything without the human**, also when a command is ready and the credentials work.

## Before the change

- Find what runs today and where: the pipeline, the environments, and who starts a release. Do not trust an old document more than the files.
- Look how the same thing is already done in another pipeline or module of the repo, and which versions are pinned.
- Name the way back before the change: how to return to the previous version, and what cannot be returned (data, a deleted resource, a released version).
- Check who else uses the resource: a shared network, cluster, image or runner.

## Frequent mistakes

- A secret in the image, in the file of the pipeline, in an argument of a build or in the log. A deleted file still stays in an earlier layer of the image and in the history of git.
- An image or an action by a name that can move (`latest`, a branch). Pin the version; pin a third-party action to its commit.
- More rights than the job needs, for example write access for a pipeline that only runs tests, or a pipeline that gives secrets to the code of a stranger's pull request.
- A container that runs as root, has no limits, or gets no signal at the end because a shell stands in front of the program.
- A health check that always passes, or one that restarts the service when only its database is slow.
- A cache or an artifact used in place of a fresh build after its input changed.
- A step that fails but does not stop the pipeline: a missing `set -e`, a pipe, `|| true`.
- A change in the plan of the infrastructure that replaces a resource where an update was meant. Read each `destroy` and `replace`.
- A resource changed by hand, which the next run of the code changes back.

## Proof

- The syntax and the linter of the tool pass; the image builds; the container starts, answers and stops cleanly.
- For the infrastructure: the plan, read line by line, with no unexpected change or deletion. The plan alone does not prove that applying it works; say so.
- For a pipeline: a run on the branch, or a clear statement that it has not run yet.
- The way back was tried where it is safe to try, or it is named as not tried.

## Ask the human

- Before each deployment, `apply`, release, publication, and before anything on production, also a restart.
- Before a deletion or a replacement of a resource, a change of access rights, of the network or of DNS.
- Before a change that costs money, or that other teams will notice.
- When a secret is missing: the human puts it in the store. Do not ask for its value and do not print it.
