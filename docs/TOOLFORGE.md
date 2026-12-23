# Running CaleidoWiki on Wikimedia Toolforge

This guide describes how to deploy and operate the public instance of CaleidoWiki at `https://caleidowiki.toolforge.org/`. It assumes a Wikimedia developer account with Toolforge membership, and no prior Toolforge experience.

Statements marked **[unverified]** could not be confirmed in the Toolforge documentation at the time of writing; check them on the first deployment and correct this guide if needed.

## Contents

1. [How the instance is built](#how-the-instance-is-built)
2. [Prerequisites](#prerequisites)
3. [Create the tool](#create-the-tool)
4. [Files used by the deployment](#files-used-by-the-deployment)
5. [First deployment](#first-deployment)
6. [Configuration](#configuration)
7. [Spending caps](#spending-caps)
8. [Storage layout](#storage-layout)
9. [Updating to a new version](#updating-to-a-new-version)
10. [Logs and health check](#logs-and-health-check)
11. [Analysing articles in advance](#analysing-articles-in-advance)
12. [Publishing analyses made elsewhere](#publishing-analyses-made-elsewhere)
13. [Stopping the service](#stopping-the-service)
14. [Data, privacy and terms](#data-privacy-and-terms)
15. [Known limits and open risks](#known-limits-and-open-risks)
16. [Checklist before announcing](#checklist-before-announcing)
17. [Unverified points](#unverified-points)
18. [References](#references)

## How the instance is built

The instance uses the Toolforge **Build Service**. Toolforge clones the public repository, builds a container image with Cloud Native Buildpacks (the Heroku Python buildpack), and runs the `web` process of the `Procfile` as the web service. The older route, a virtual environment on NFS served by uWSGI from `$HOME/www/python/src/app.py`, is not used: the Build Service installs dependencies reproducibly inside the image, picks the Python version from the repository, and keeps the image off the shared file system.

At run time:

- one gunicorn worker with eight threads serves the WSGI application `caleidowiki.wsgi:app`;
- the application keeps the queue of analyses in memory and runs one analysis at a time as a child process (`caleidowiki run …`) inside the same container;
- each analysis writes JSON to the data folder and static HTML to the site folder, both on the tool's NFS storage, and reads and writes an SQLite cache there;
- the lead and body layers load the LaBSE sentence-embedding model (CPU) inside the child process; the model files are kept on NFS and downloaded once;
- model calls go to OpenRouter over HTTPS, within the spending caps described below.

## Prerequisites

- A Wikimedia developer account that is a member of the Toolforge project, with an SSH key registered in the account settings.
- An SSH client on the local computer.
- An OpenRouter API key, preferably a key used only by this instance.
- A contact for the User-Agent sent to Wikimedia APIs: a web page or a wiki user page (`CALEIDOWIKI_CONTACT`, see [Configuration](#configuration)).

## Create the tool

1. Open <https://toolsadmin.wikimedia.org/tools/>, choose "Create new tool" in the "Your tools" sidebar, and fill in the form with the name `caleidowiki`. The name becomes part of the address (`https://caleidowiki.toolforge.org/`) and cannot be changed later.
2. Log out of toolsadmin and log in again, so that the new tool group is picked up.
3. Optionally, in toolsadmin, create the tool's Toolhub record from the contents of `toolinfo.json` (see [Checklist](#checklist-before-announcing)).

## Files used by the deployment

| File | Purpose |
|---|---|
| `Procfile` | `web`: the gunicorn command of the web service. `fetch-model`: a one-off command that downloads the LaBSE model. |
| `requirements.txt` | Installed by the buildpack with `pip install -r requirements.txt`: CaleidoWiki with the `embed` extra, gunicorn, and the CPU-only PyTorch index. |
| `.python-version` | Python version used by the buildpack (`3.12`). |
| `toolinfo.json` | Toolhub record of the tool. |
| `caleidowiki/wsgi.py` | Builds the WSGI application from environment variables. |

The buildpack uses exactly one of `requirements.txt`, `poetry.lock` or `uv.lock`; `pyproject.toml` alone is not detected. That is why `requirements.txt` exists even though `pyproject.toml` lists the same dependencies.

`requirements.txt` adds the PyTorch CPU wheel index (`--extra-index-url https://download.pytorch.org/whl/cpu`). Without it, pip installs the default Linux wheel of PyTorch with its CUDA libraries, several gigabytes that the instance cannot use, since Toolforge has no GPUs. The CPU wheels carry a `+cpu` local version, which pip prefers over the PyPI wheel of the same version.

The web service listens on port 8000, the port the Build Service expects.

## First deployment

All commands below run on the Toolforge login host, as the tool account. Run each block separately.

Log in to Toolforge:

```bash
ssh <shell-username>@login.toolforge.org
```

Switch to the tool account:

```bash
become caleidowiki
```

Create the folders for data, reports, cache and model files on the tool's NFS storage:

```bash
mkdir -p /data/project/caleidowiki/data /data/project/caleidowiki/site /data/project/caleidowiki/cache /data/project/caleidowiki/models/huggingface
```

Set the environment variables listed in [Configuration](#configuration). Each `create` command prompts for the value, which keeps it out of the shell history; for example:

```bash
toolforge envvars create CALEIDOWIKI_DATA
```

Set the API key the same way, typing or pasting it at the prompt (never as a command-line argument, never in a file in the tool's home):

```bash
toolforge envvars create OPENROUTER_API_KEY
```

Check the names that are set (the values of secrets should not be printed on a shared screen):

```bash
toolforge envvars list
```

Build the image from the public repository (main branch):

```bash
toolforge build start --ref main https://github.com/Flame88-pro/caleidowiki-project
```

Read the build log (run it again until the build has ended):

```bash
toolforge build logs
```

Confirm that the build succeeded (`Status: ok`):

```bash
toolforge build show
```

Find the image name, expected to be `tool-caleidowiki/tool-caleidowiki:latest`:

```bash
toolforge jobs images
```

Download the LaBSE model (about 1.8 GB) to NFS once, with a one-off job that runs the `fetch-model` entry of the `Procfile`:

```bash
toolforge jobs run fetch-model --image tool-caleidowiki/tool-caleidowiki:latest --command fetch-model --mount=all --mem 4Gi --wait 1800
```

Check its output if it did not finish with success:

```bash
toolforge jobs logs fetch-model
```

Write the web service settings to `$HOME/service.template`, so that `toolforge webservice start` and `restart` always use them:

```bash
cat > $HOME/service.template <<'EOF'
type: buildservice
mount: all
cpu: 2
mem: 4Gi
health-check-path: /healthz
EOF
```

Start the web service:

```bash
toolforge webservice start
```

Check that it runs:

```bash
toolforge webservice status
```

Open `https://caleidowiki.toolforge.org/healthz` (expected answer: `ok`), then `https://caleidowiki.toolforge.org/`. The address may take a few minutes to become reachable after the first start.

Without `service.template`, the equivalent command is:

```bash
toolforge webservice buildservice start --mount=all --cpu 2 --mem 4Gi --health-check-path /healthz
```

`--mount=all` is required: without it the container does not see `/data/project/caleidowiki`, and data, reports, cache and model would be lost at every restart.

## Configuration

Toolforge environment variables are set with `toolforge envvars create NAME` and injected into the web service and into jobs when they start. They are not expanded: paths must be written in full. After any change, restart the web service (`toolforge webservice restart`).

| Variable | Suggested value | Meaning |
|---|---|---|
| `OPENROUTER_API_KEY` | (secret) | Key for the model layers. Without it, only the layers without a model run. |
| `CALEIDOWIKI_DATA` | `/data/project/caleidowiki/data` | Layer outputs (JSON) and the spending ledger `web_spend.jsonl`. |
| `CALEIDOWIKI_SITE` | `/data/project/caleidowiki/site` | Static HTML reports served by the application. |
| `CALEIDOWIKI_CACHE` | `/data/project/caleidowiki/cache/caleidowiki.sqlite` | SQLite cache of Wikimedia API responses and vectors. |
| `HF_HOME` | `/data/project/caleidowiki/models/huggingface` | Where the LaBSE model is stored and read. |
| `CALEIDOWIKI_ALLOWED_HOSTS` | `caleidowiki.toolforge.org` | Host names accepted in the `Host` header; other hosts get 403. |
| `CALEIDOWIKI_CONTACT` | `https://caleidowiki.toolforge.org/` or a wiki user page | Contact in the User-Agent sent to Wikimedia APIs. |
| `CALEIDOWIKI_TERMS_URL` | `https://wikitech.wikimedia.org/wiki/Wikitech:Cloud_Services_Terms_of_use` | Address of the hosting service's end-user terms of use, linked from the home page next to the privacy statement. |
| `CALEIDOWIKI_LANG` | `en` | Language of the page and of the reports (`en` or `it`). |
| `CALEIDOWIKI_MAX_USD` | `0.50` | Spending cap for each analysis, in US dollars (default 0.5). |
| `CALEIDOWIKI_DAILY_USD` | `3` | Spending cap per UTC day (default 3). |
| `CALEIDOWIKI_MONTHLY_USD` | chosen by the maintainer, see below | Spending cap per UTC month. Unset means no monthly cap: always set it on a public instance. |
| `CALEIDOWIKI_MAX_QUEUE` | `5` | Maximum number of queued or running analyses (default 5). |
| `CALEIDOWIKI_ALLOW_STOP` | `false` | Whether visitors may stop an analysis. Off by default on a hosted instance, since any visitor could stop anyone's analysis. |
| `CALEIDOWIKI_MIN_INTERVAL` | `30` | Minimum seconds between two accepted submissions, for all visitors together (default 30 on a hosted instance). |
| `CALEIDOWIKI_REQUIRE_ORIGIN` | `true` | Refuse POST requests that carry neither `Origin` nor `Referer` (default on a hosted instance). |

The User-Agent sent to Wikimedia APIs is `CaleidoWiki/<version> (<CALEIDOWIKI_CONTACT>)`. The Wikimedia User-Agent policy asks for a descriptive client name with a way to reach the operator (a web page, an e-mail address, or a wiki user page); requests with a generic User-Agent may be blocked.

The Section Alignment dataset (`CALEIDOWIKI_ALIGNMENT_DB`) is not installed on Toolforge: it takes several gigabytes. Without it, the structure layer prints a note and aligns sections with shared links, titles, position and LaBSE similarity of titles and contents. Leave the variable unset.

Names of environment variables are visible to other Toolforge users; values are visible only to the tool's code and maintainers. Do not store the API key in the tool's home directory: files there are readable by other Toolforge users unless their permissions are changed.

### Processor threads

The similarity model opens one thread per core of the node (8), while the container is given 2: the threads wait for one another. Set the number explicitly; on 23 December 2026, 300 sentences took 18 seconds with it and more than two and a half minutes without. Peak memory was 1 GB.

```bash
toolforge envvars create OMP_NUM_THREADS 2
```

## Spending caps

Three caps apply to the analyses started from the web page:

- per analysis: `CALEIDOWIKI_MAX_USD`, suggested 0.50 US dollars;
- per day: `CALEIDOWIKI_DAILY_USD`, suggested 3 US dollars;
- per month: `CALEIDOWIKI_MONTHLY_USD`, to be chosen.

When the daily or monthly cap is reached, new analyses are refused until the next UTC day or month. Spending is recorded in `web_spend.jsonl` in the data folder. While an analysis runs, each paid call is also written to `web_spend.running`; if the container is restarted, that amount is added to the ledger at the next start, with state `interrupted`.

A new analysis is prepared in `data/_staging` and replaces the published one only if it covers at least the same languages and parts; the version replaced is kept in `data/_previous`.

A full analysis of one article costs about 0.05 to 0.35 US dollars, depending on the number of languages and the length of the article. A monthly cap `M` therefore allows roughly `M / 0.35` to `M / 0.05` analyses; for example, 15 US dollars allow between about 40 and 300 analyses. Without a monthly cap, the daily cap alone allows up to about 90 US dollars a month. A reasonable start is a monthly cap equal to the amount one is ready to lose in the worst case, adjusted after a month by reading the ledger.

As a second line of defence, set a credit limit on the OpenRouter key itself, if the provider offers one for the key in use **[unverified]**: it also bounds spending that the ledger does not see (for example jobs run without `--record-spend`, see below).

## Storage layout

| Path | Content | Size |
|---|---|---|
| `/data/project/caleidowiki/data/` | JSON outputs per article, spending ledger | a few MB per article |
| `/data/project/caleidowiki/site/` | HTML report per article, index, copies of the JSON | a few MB per article |
| `/data/project/caleidowiki/cache/` | SQLite cache | grows with the number of articles; tens to hundreds of MB |
| `/data/project/caleidowiki/models/huggingface/` | LaBSE model | about 1.8 GB |

The NFS storage quota of a tool is not documented on the pages consulted **[unverified]**. Check the usage from time to time:

```bash
du -sh /data/project/caleidowiki/*
```

Inside Build Service containers `$HOME` is not the tool's home: the application uses only the absolute paths set in the environment variables. The container's own file system (including `/tmp`, about 9 GB shared with the image) is lost at every restart.

## Updating to a new version

Push the new version to the main branch of the public repository, then rebuild the image:

```bash
toolforge build start --ref main https://github.com/Flame88-pro/caleidowiki-project
```

Wait for `Status: ok`:

```bash
toolforge build show
```

Restart the web service on the new image:

```bash
toolforge webservice restart
```

A restart empties the queue: analyses queued or running at that moment are lost and must be started again. Reports already written stay on NFS. Restart when the page shows no active analysis.

To deploy a tagged release instead of the branch, pass the tag to `--ref`. Commit hashes are not accepted by `--ref`.

### Updating the code without a new image

An update image may not fit the registry quota (1 GiB) while the image in service is still stored: the build then ends with "failed to export". When the dependencies have not changed, the new code can be placed beside the image instead. From a checkout on your computer:

```
git archive --format=tar main caleidowiki LICENSE | ssh login.toolforge.org "sudo -niu tools.<tool> bash -c 'mkdir -p ~/app && tar -x -C ~/app'"
```

On the tool account, once (the space before `--chdir` is needed, otherwise the command reads it as an option of its own):

```
toolforge envvars create GUNICORN_CMD_ARGS " --chdir /data/project/<tool>/app"
toolforge webservice restart
```

The web process and the analyses it starts then use the code in `app`; the image still provides Python and the libraries. After a later successful build, delete the variable, or the old code in `app` keeps being used. During a restart the old and the new container overlap for a few minutes and fill the memory quota: one-off jobs do not start until the old one has gone.

## Logs and health check

Follow the web service logs (gunicorn messages and errors; no access log is written):

```bash
toolforge webservice buildservice logs -f
```

Open a shell inside a container built from the current image, for diagnosis:

```bash
toolforge webservice buildservice shell
```

`/healthz` answers `ok` with status 200 without checking the `Host` header, so the Kubernetes probe can reach it. With `health-check-path: /healthz` in `service.template`, Toolforge restarts the service when the check fails.

`/status.json` returns the queue and the spending of the day and month as JSON; it is a quick way to see whether an analysis is running before a restart.

## Analysing articles in advance

A set of articles can be analysed before the instance is announced, so that the index already offers some reports. Long-running work must not run on the login host: use one-off jobs. For example, for article Q581730:

```bash
toolforge jobs run analyse-q581730 --image tool-caleidowiki/tool-caleidowiki:latest --mount=all --cpu 2 --mem 4Gi --command "caleidowiki --cache /data/project/caleidowiki/cache/jobs.sqlite run Q581730 --max-usd 0.50 --record-spend --out /data/project/caleidowiki/data --site /data/project/caleidowiki/site"
```

Read its output:

```bash
toolforge jobs logs analyse-q581730
```

Notes:

- Jobs receive the same environment variables as the web service (API key, `HF_HOME`, `CALEIDOWIKI_LANG`).
- Each job writes the report of its article and rebuilds the index; the web page shows the new report at once.
- With `--record-spend` the job adds its spending to the ledger of the web page (`web_spend.jsonl` in the data folder), so it counts towards the daily and monthly caps. A job is not stopped by those caps: only its own `--max-usd` limits it.
- The job uses its own cache file (`jobs.sqlite`). SQLite on a network file system is fragile under concurrent writers; a separate file avoids two processes writing the same cache.
- Run one job at a time, preferably when no analysis is running on the web page: the web service with 4 GiB and a job with 4 GiB together use the default memory quota of a tool (8 GiB).
- Replace `Q581730` with a Wikidata id, `lang:Title`, or a Wikipedia URL. Job names must be unique among existing jobs; delete finished jobs with `toolforge jobs delete <name>`.

## Publishing analyses made elsewhere

Analyses already made on another computer can be published without running them again, at no model cost: an analysis is the folder `data/<qid>/` of JSON files, and the reports are rebuilt from it.

Pack the article folders on the computer that holds them, leaving out everything else in `data/` (spending ledger, backups, datasets):

```bash
tar czf analyses.tar.gz -C data Q581730 Q34981 Q204992
```

Copy the archive to the Toolforge login host:

```bash
scp analyses.tar.gz <shell-username>@login.toolforge.org:
```

On the login host, make the archive readable by the tool, then unpack it as the tool account **[unverified: the tool account must be able to read the file in the personal home; otherwise use `take` as described in the Toolforge help]**:

```bash
chmod 644 analyses.tar.gz
```

```bash
become caleidowiki
```

```bash
tar xzf /home/<shell-username>/analyses.tar.gz -C /data/project/caleidowiki/data
```

Restart the web service: on start it rebuilds the index and the report pages from the data folder, in the language set by `CALEIDOWIKI_LANG`.

```bash
toolforge webservice restart
```

The reports show the revisions that were current when each analysis was made; each page states its revision dates.

## Stopping the service

Stop the web service:

```bash
toolforge webservice stop
```

Reports and data remain on NFS; `toolforge webservice start` brings the page back with the same settings.

To stop all spending immediately without stopping the page, delete the API key and restart; the page then runs only the layers without a model:

```bash
toolforge envvars delete OPENROUTER_API_KEY
```

```bash
toolforge webservice restart
```

## Data, privacy and terms

What the instance stores:

- the article references submitted (Wikidata id, title or Wikipedia URL), the languages chosen, cost and outcome of each analysis, in `web_spend.jsonl`;
- the outputs and reports of each analysis, which are public on the site;
- cached responses of Wikimedia APIs.

It stores no information about visitors: no IP addresses, no user agents, no cookies, no accounts, no access log. Requests reach the tool through the Toolforge front proxy. The last analyses (article, languages, state, cost) are shown on the page and in `/status.json` to every visitor.

What is sent to third parties: the text of Wikipedia articles (already public) is sent to OpenRouter and, through it, to the model provider. No visitor data is sent. The pages load no resources from outside the tool.

Obligations of a Toolforge tool, from the Toolforge Rules and the Cloud Services Terms of use:

- the code must be published under an OSI-approved licence (CaleidoWiki: AGPL-3.0-or-later);
- the tool must benefit the Wikimedia movement;
- the tool must not collect personal information of end users beyond what the terms allow; IP addresses and user agents count as personal information;
- the tool's home page must link to the Cloud Services end-user Terms of use and provide a relevant privacy statement;
- background or scheduled work runs under the tool account, never under a personal account;
- heavy processes do not run on the login hosts.

The Terms of use also restrict third-party resources that collect or transmit personal information of end users. Server-side calls to OpenRouter carry no end-user data; whether they need any further disclosure under the Cross Site Policy was not checked **[unverified]**. Mentioning them in the privacy statement is recommended.

## Known limits and open risks

- **Memory.** Each analysis loads LaBSE (about 1.8 GB of weights, 2 to 3 GB of memory with PyTorch) in a child process inside the web container. The container limit (`mem: 4Gi`) covers the web process and the child together. If the child exceeds the limit, the kernel stops it and the analysis fails, or the whole container is restarted and the queue is lost **[unverified: behaviour on out-of-memory]**. Up to 6 GiB per container can be set without a request; more needs a quota request on Phabricator.
- **CPU.** Sentence embeddings run on CPU. With `cpu: 2` an analysis takes several minutes; with the default 0.5 CPU it would be much slower.
- **Restarts lose the queue.** Queued and running analyses live in the memory of the web process. Any restart (update, configuration change, failed health check, node maintenance) discards them. Completed reports are not affected.
- **One worker.** The queue lives in a single process, so gunicorn must run exactly one worker. More traffic is handled by its threads; analyses never run in parallel.
- **Anyone can start analyses.** There is no login. Every visitor can spend money until the daily or monthly cap is reached, and can fill the queue up to `CALEIDOWIKI_MAX_QUEUE`. The caps, the minimum interval between submissions, and the Toolforge proxy limit of 100 requests per minute per source IP are the only protections.
- **Shared files on NFS.** Web analyses and jobs write to the same data and site folders; running both at once may leave the index briefly inconsistent until the next rebuild.
- **No alignment dataset.** Section alignment uses heuristics and LaBSE only.
- **Fallback without embeddings.** If the image with PyTorch cannot be built (build quota) or does not fit in memory, remove `.[embed]` and `torch` from `requirements.txt` in favour of `.`; the instance then offers structure, tables, works, history and report, and the lead and body steps are reported as failed. A smaller embedding model would require a code change and a new calibration of the thresholds, which are tuned for LaBSE.

## Checklist before announcing

- [ ] `https://caleidowiki.toolforge.org/healthz` answers `ok`; the home page opens.
- [ ] `toolforge envvars list` shows all the variables of [Configuration](#configuration), including `CALEIDOWIKI_MONTHLY_USD` and `CALEIDOWIKI_ALLOWED_HOSTS`.
- [ ] No API key or other secret is stored in the tool's home or in the repository.
- [ ] A credit limit is set on the OpenRouter key, if available.
- [ ] One analysis started from the page completes; the cost appears on the page and in `web_spend.jsonl`.
- [ ] The model is on NFS (`du -sh /data/project/caleidowiki/models`), so a restart does not download it again.
- [ ] A restart (`toolforge webservice restart`) brings the page back with all reports.
- [ ] The home page links to the Cloud Services end-user Terms of use and to a privacy statement describing what is stored and what is sent to OpenRouter.
- [ ] The tool is registered in Toolhub (toolinfo record in toolsadmin, or the URL of `toolinfo.json` registered in Toolhub).
- [ ] A few articles have been analysed in advance, so the index is not empty.

## Unverified points

- Whether the buildpack accepts the `--extra-index-url` line and the local path `.[embed]` in `requirements.txt` (standard pip syntax, not mentioned in the Toolforge or Heroku pages consulted).
- The exact Python versions available to the buildpack; `3.12` is listed as supported in the Heroku Python support page, and the format `3.12` (major version only) in `.python-version` is assumed.
- Whether extra `Procfile` entries such as `fetch-model` are accepted as job commands: shown in the Build Service image documentation, while the Python buildpack tutorial says only `web` is supported.
- Whether the `caleidowiki` console script is on the `PATH` of jobs run from the image.
- Whether `toolforge build clean` would also remove the image in service. The default registry quota is 1 GiB (`toolforge build quota`); this image takes about 660 MiB of it.
- NFS storage quota of a tool.
- Whether `PORT` is set in Build Service web containers; the `Procfile` binds to port 8000, which the documentation names as the expected port.
- Whether `cpu` and `mem` in `service.template` apply to the `buildservice` type exactly as on the command line (both keys are listed as valid).
- Behaviour on out-of-memory (child process stopped vs container restarted).
- Outbound HTTPS from Toolforge Kubernetes to external services such as OpenRouter: not described in the pages consulted; widely used by existing tools.
- Whether the front proxy preserves the `Host` header `caleidowiki.toolforge.org` as received by the application.
- Whether server-side calls to an external model API require disclosure under the Cloud Services Cross Site Policy.
- Whether a per-key credit limit is available on the OpenRouter key in use.

## References

- Toolforge tool accounts: <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Tool_Accounts>
- Build Service: <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Build_Service>
- Building container images: <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Building_container_images>
- Python Build Service tutorial: <https://wikitech.wikimedia.org/wiki/Help:Toolforge/My_first_Buildpack_Python_tool>
- Web services (limits, `service.template`, health checks): <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Web>
- Python web services (uWSGI route): <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Web/Python>
- Environment variables: <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Envvars_Service>
- Jobs framework: <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Jobs_framework>
- Kubernetes (memory per pod, ephemeral storage): <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Kubernetes>
- Toolforge Rules: <https://wikitech.wikimedia.org/wiki/Help:Toolforge/Rules>
- Cloud Services Terms of use: <https://wikitech.wikimedia.org/wiki/Wikitech:Cloud_Services_Terms_of_use>
- Wikimedia User-Agent policy: <https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy>
- Toolhub: <https://meta.wikimedia.org/wiki/Toolhub> and the toolinfo schema: <https://meta.wikimedia.org/wiki/Toolhub/Data_model>
- Heroku Python support (versions): <https://devcenter.heroku.com/articles/python-support>
- Heroku Python behaviour (package managers): <https://devcenter.heroku.com/articles/python-behavior-in-heroku>
