# DA AYR Beta WebApp

This is a repo created and maintained by The National Archives for the Access Your Records (AYR) project. It holds a Flask application based from the [Land Registry GOV.UK Frontend Flask template repo](https://github.com/LandRegistry/govuk-frontend-flask). Currently the intention is to deploy this via AWS Lambda and API Gateway but you can run it however you would like.

## Getting started

### Quick start with Docker

For the full local stack, ensure Docker Compose and OpenSSL are available, then run these commands from the repository root:

```shell
make setup
make start
```

For local sign-in (test accounts only):

- `testuser` / `password123`: all-access account, including download access.
- `standarduser` / `password123`: view access to the `Testing A` transferring body, without download access.

`make setup` generates the local certificates and builds the webapp image. See [Local development with docker](#local-development-with-docker) for service URLs and details.

Docker does not install Git hooks on your host. Before committing or pushing changes to this repository, ensure that the hooks are installed by following [Setup Poetry environment](#setup-poetry-environment).

### Setup Poetry environment

[Install poetry](https://python-poetry.org/docs/)
Check poetry has been installed using:

```shell
poetry --version
```

Then install the required dependencies using:

```shell
poetry install
```

Install the host Node dependencies required by the local hooks:

```shell
npm install
```

Install the Git hooks from the repository root so pre-commit checks run automatically before each commit:

```shell
poetry run pre-commit install
```

You can now access the virtual environment created by poetry with:

```shell
poetry shell
```

in which you can run all of the following commands. Alternatively you can prefix all of the following commands with `poetry run`.

### Install PostgreSQL

PostgrSQL is a dependency required for running unit tests, which are reliant on [testing.postgresql](https://github.com/tk0miya/testing.postgresql).
[Download & Install PostgreSQL](https://www.postgresql.org/download/)

To verify that PostgreSQL is installed on your machine you can use:

```shell
psql --version
```

and

```shell
initdb --version
```

Optionally, you can also install pgAdmin for easier administration and monitoring of the PostgreSQL database. PgAdmin is a tool that provides a modern GUI and tools that make it easier to perform actions.

[(Optional) Download & Install pgAdmin](https://www.pgadmin.org/download/)

### Set up commit signing

GitHub rulesets for the AYR repo prevent pull requests that contain unsigned commits from being merged with the main branch. To avoid having to modify PRs that contain unsigned commits, you should configure signed commits before making a first PR using the guide below.

[Configure signed commits using the TDR dev documentation](https://github.com/nationalarchives/tdr-dev-documentation/blob/master/manual/development-setup/signed-commits.md)

### Get GOV.UK Frontend assets

For convenience a shell script has been provided to download and extract the GOV.UK Frontend distribution assets

```shell
./build.sh
```

## Design Systems and Components

This service uses established government and TNA design systems wherever possible.

We do not reinvent UI patterns that already exist and have been researched, tested, and made accessible.

### Sources of truth

We rely on:

- [GOV.UK Design System](https://design-system.service.gov.uk/) for styles, components, patterns, and accessibility guidance
- [The National Archives Design System](https://design-system.nationalarchives.gov.uk/) for TNA-branded components and patterns
- [TNA Frontend](https://nationalarchives.github.io/tna-frontend-docs/) for the technical implementation, including Jinja templates

These sources are the authority for what components exist and how they should behave.

### Component decision hierarchy

Before creating or modifying a UI component:

1. Use a GOV.UK Design System component if one exists.
2. Otherwise, use a TNA Design System component.
3. Only create a service-specific component as a last resort.

Creating new components must be justified and documented. Preference should be given to contributing upstream where possible.

### Our implementation choices

This service is built using:

- Server-rendered HTML
- Jinja templates and macros
- Progressive enhancement
- Minimal, optional JavaScript

We follow the principles set out in the [GOV.UK Service Manual for progressive enhancement](https://www.gov.uk/service-manual/technology/using-progressive-enhancement).

Client-side frameworks and single-page application architecture are not our default approach.

### What we deliberately do not do

- Duplicate GOV.UK or TNA components locally
- Reimplement components in JavaScript frameworks
- Make JavaScript a dependency for core user journeys

### Repo-specific UI conventions (this repo only)

For extending or modifying components, follow the GOV.UK Design System guidance first:

- [Extending and modifying components (GOV.UK Design System)](https://design-system.service.gov.uk/get-started/extending-and-modifying-components/)

Local convention: keep class prefixes distinct so custom styles are easy to identify and maintain.

- Treat `govuk-` as reserved for GOV.UK Design System classes and macros.
- Treat `tna-` as reserved for TNA Design System and TNA Frontend classes and macros.
- For AYR-specific classes, use an `ayr-` prefix (or a feature-scoped prefix based on the same idea) so custom code is clearly distinguishable from upstream design system code.

If local needs conflict with the GOV.UK guidance, treat that as an explicit design decision and document the reason in the pull request.

These conventions help avoid ambiguity when maintaining templates, reviewing pull requests, and deciding what should be contributed upstream.

### CSS / SCSS

We have the `app/static/src/scss/main.scss` file in the repo which we include all scss via partial scss files.

This needs to be converted using `sass` to a `app/static/src/css/main.css` file which we include in the `app/templates/base.html` template which we use as a base for all of our html files.

To build `main.css` file you can run the npm build script which runs `sass` by first installing the npm packages and then using:

```shell
npm run build
```

or if you'd like to watch for changes use:

```shell
npm run dev
```

To lint all CSS use:

```shell
npm run lint
```

### SCSS files

If you need to add any new style files, then you can create a [partial scss](https://sass-lang.com/guide/#partials) file, with filename prefixed by an underscore to mark it as such and then include it in the main.scss file using `@use`.

e.g. for `_foo.scss`, add `@use "includes/foo";` at the top of the file that needs it.

Note: unlike the older `@import` syntax, `@use` requires any mixins, variables or functions from the imported file to be namespaced with the filename. For example, a mixin called `on-mobile` defined in `_header.scss` must be called as `@include header.on-mobile { ... }`. To import all names without a namespace prefix, use `@use "includes/foo" as *;`.

### Set up SSL Certificate

For local development we have decided to require an SSL certificate so that we run our development server with SSL so we are closer to a production system where we intend to use SSL also. We specify the flask cli flags `FLASK_RUN_CERT=cert.pem` and `FLASK_RUN_KEY=key.pem` in the `.flaskenv`, which expect a `cert.pem` and corresponding `key.pem` file in the root of the repo.

You will need to create the cert-key pair with:

  ```shell
  poetry run openssl req -x509 -newkey rsa:4096 -nodes -out cert.pem -keyout key.pem -days 365
  ```

  and fill out the its prompts with information that you want (it does not matter as it is only being used for a development server).

  **Note:** this command creates a cert-key pair valid for 365 days, but you can amend this as you wish.

When you access the application in a new browser for the first time with one of these keys you will have to tell it you trust the certificate, but then you should not be asked again.

**Note:** [flask-talisman](###HTTP-security-headers) should redirect http requests to https but whenever running the flask development server with a certificate, this doesn't seem to do the redirection. We plan to investigate but for now we will have to deal without this redirection in local dev.

### Set Flask Configuration Variables

Set the Flask Configuration Variables either with either:

- Environment Variables:
  1. Set all desired environment variables for all of the variables specified in `.env.env_var.template`. For convenience you can do this by running the following in the root of the repo:

    ```shell
    cp .env.env_var.template .env
    ```

    and filling out the `.env` file as desired.

- AWS Secrets Manager values:
  1. Set up your AWS credentials or log into an AWS account with the AWS CLI environment so that the desired AWS IAM user or role is set up.
  2. Make sure all of the properties (not the hardcoded values) in the `BaseConfig` class are set in the AWS Secrets Manager for this account.
  3. Set all desired environment variables for all of the variables specified in `env.aws_secrets_manager.template`. For convenience you can do this by running the following in the root of the repo:

    ```shell
    cp .env.aws_secrets_manager.template .env
    ```

    and filling out the `.env` file as desired.

**Note:** `AWSSecretsManagerConfig` depends on a `boto3` session which, when developing locally, can be set to use a specific AWS Profile by setting the environment variable `DEFAULT_AWS_PROFILE`.

### Run app

Ensure you set the above environment variables in the `.env` file as appropriate before running the Flask application with:

```shell
flask run
```

You should now have the app running on <https://localhost:5000/>

**Note:** Unless you have changed the `FLASK_APP` value in the `.flaskenv` file to point to another application entrypoint other than `main_app`, you must specify the `CONFIG_SOURCE` environment variable (as populated by the env file templates), to be either `AWS_SECRETS_MANAGER` or `ENVIRONMENT_VARIABLES` otherwise `flask run` will raise an error.

## Local development with docker

The webapp depends on keycloak, a postgres instance holding metadata, an s3 bucket storing associated records and then an opensearch instance that is populated from those 2 via `data_management/opensearch_indexer`. For ease of use, the root `docker-compose.yml` spins up all these dependencies, plus the webapp itself, using RustFS as a local replacement for an actual AWS s3, and populates them with consistent test data.

The same compose file is used for local development, running the browser e2e tests and CI. The root `Makefile` wraps it (using the tracked `.docker.env` file for configuration):

| Command | What it does |
|---|---|
| `make setup` | Generates the local TLS certs (if missing) and builds the webapp image |
| `make start` | Starts the full stack in the background |
| `make stop` | Stops the stack **and deletes its volumes**, so postgres is rebuilt from `dev-data.sql` on the next `make start` |
| `make e2e` | Builds the e2e image and runs the browser e2e tests against the running stack |
| `make test` | Installs Poetry development dependencies and runs `app/tests`; requires local PostgreSQL but not the Docker stack |

### Prerequisites

1. Have `docker` installed
2. Run `make setup`. This creates the certs the stack needs in `local_services/webapp_postgres_certs`, `local_services/opensearch_certs`, `local_services/keycloak_certs` and `local_services/rustfs_certs`, and builds the webapp image.

### Running the stack

```shell
make start
```

It will take a minute or two to spin up the stack, in particular opensearch and keycloak take a little while. You can check their progress in each container's logs (e.g. `docker logs da-ayr-beta-webapp-keycloak-1`). Starting the stack also:

- loads the test metadata in `local_services/dev-data.sql` into the webapp postgres database (only when its volume is first created)
- imports the `tdr` keycloak realm from `local_services/import/realm-export.json`, including two test users, `testuser` and `standarduser`, both with the password `password123`
- uploads the test files in `local_services/files` to RustFS (`rustfs-init`)
- restores the OpenSearch index from the snapshot in `local_services/snapshots` (`opensearch-restore`)

Once the stack is running the webapp is available at <https://localhost:5000> (you will get a browser warning for the self-signed certificate). The other services are available at:

| Service | URL / port |
|---|---|
| Keycloak | `http://localhost:8080` and `https://localhost:8443` |
| RustFS (S3 API / console) | `http://localhost:9000` / `http://localhost:9001` |
| OpenSearch / Dashboards | `http://localhost:9200` / `http://localhost:5601` |
| Webapp postgres | `localhost:5433` |

If one of those ports is already in use on your machine you can override the webapp and postgres ports without editing `.docker.env`, by setting them in your shell, for example:

```shell
WEBAPP_HOST_PORT=8000 WEBAPP_POSTGRES_PORT=5434 make start
```

If you change `WEBAPP_HOST_PORT`, use the same value in `.env.e2e_tests` when running the e2e tests.

### Running the webapp outside of docker

If you would rather run Flask locally (for example to use a debugger), start the stack as above, stop the `webapp` container, and point the `.env` in the root of the repo at the stack's services:

```
export KEYCLOAK_BASE_URI=http://localhost:8080
export KEYCLOAK_REALM_NAME=tdr
export KEYCLOAK_CLIENT_ID=ayr-beta
export KEYCLOAK_CLIENT_SECRET=<the client secret from .docker.env>


export DB_PORT=5433
export DB_HOST=localhost
export DB_NAME=local_db
export DB_USER=local_db_user
export DB_PASSWORD=local_db_user_password


export AWS_ENDPOINT_URL=http://localhost:9000
export AWS_ACCESS_KEY_ID=ROOTNAME
export AWS_SECRET_ACCESS_KEY=CHANGEME123

export OPEN_SEARCH_HOST=http://localhost:9200
export OPEN_SEARCH_USE_SSL=false
export OPEN_SEARCH_VERIFY_CERTS=false
export OPEN_SEARCH_TIMEOUT=10

export DB_SSL_ROOT_CERTIFICATE=local_services/webapp_postgres_certs/root-ca.pem
```

Then you can run the flask server with `flask run`.

### Running the e2e tests

With the stack running, from the root of the repo:

```shell
make e2e
```

This runs the tests in chromium, firefox and webkit against `https://127.0.0.1:${WEBAPP_HOST_PORT}` using the values in `.env.e2e_tests` (copy `.env.e2e_tests.template` if you do not have one yet).

## Local dev without docker

### Running webapp postgres db without docker

Provided is the file `dev-data.sql` which can be used to restore a database on a postgres instance.
This is the database that is assumed to be used for our end to end tests which depend on data.
To use this database, you will need to:

1. connect to a database on a postgres instance with the user you want to own the new database: `psql -U username`
2. create a new database, e.g. `CREATE DATABASE ayr;`
3. exit from the `psql` connection
4. restore the data dump `dev-data.sql` with `psql -U username -d ayr -f dev-data.sql`

NOTE: The db info used here will need to be used in the config as detailed in the config section.

## Connecting your own opensearch cluster

You will need to specify:

- `OPEN_SEARCH_HOST`
- `OPEN_SEARCH_USERNAME` (can be left empty if running with the AWS config as that would use AWS4Auth signing)
- `OPEN_SEARCH_PASSWORD` (can be left empty if running with the AWS config as that would use AWS4Auth signing)
- `OPEN_SEARCH_CA_CERTS` can be left empty if running on a system where the certificate for the opensearch cluster is already trusted by the system.
- `OPEN_SEARCH_TIMEOUT`

If creating your own cluster, you can create the keys as detailed in the docker section.

### Running Keycloak without docker

It is possible to set up a local Keylcoak instance for development of Keycloak authentication pages. This repository: https://github.com/nationalarchives/tdr-auth-server/blob/master/README.md contains a readme which can be used to setup Keycloak or follow the steps below.

1. Clone the TDR Auth Server repository
2. Sign in to Keycloak
3. Select realm settings
4. [Top right] Select Action dropdown
5. Select Partial Export
6. Save the file as ```tdr-realm-export.json``` in the root directory
7. Build the keycloak docker image using the following command
```
docker build -t tdr-auth-server .
```
8. Run the docker image with the following command:
```
docker run -it --rm --name tdr-auth-server -p 8081:8080 \
-e KEYCLOAK_ADMIN=admin \
-e KEYCLOAK_ADMIN_PASSWORD=admin \
-e KEYCLOAK_IMPORT=/keycloak-configuration/tdr-realm.json \
-e REALM_ADMIN_CLIENT_SECRET=someValue \
-e CLIENT_SECRET=someValue \
-e BACKEND_CHECKS_CLIENT_SECRET=someValue \
-e REPORTING_CLIENT_SECRET=someValue \
-e USER_ADMIN_CLIENT_SECRET=someValue \
-e ROTATE_CLIENT_SECRETS_CLIENT_SECRET=someValue \
-e KEYCLOAK_CONFIGURATION_PROPERTIES=intg_properties.json \
-e FRONTEND_URL=someValue \
-e GOVUK_NOTIFY_API_KEY_PATH=someValue \
-e GOVUK_NOTIFY_TEMPLATE_ID_PATH=someTemplateId \
-e DB_VENDOR=h2 \
-e SNS_TOPIC_ARN=someTopicArn \
-e TDR_ENV=intg \
-e KEYCLOAK_HOST=localhost:8081 \
-e KC_DB_PASSWORD=password \
-e BLOCK_SHARED_PAGES=false tdr-auth-server
```

9. Set the TDR Keycloak theme via the admin panel

Tip: the quickest way to view the TDR login theme (that is displayed to TDR users) is to (while logged into the console):

10. Select the "Master" Realm (top left, below the keycloak logo) if it's not already selected
11. Select "Realm roles" in the sidebar
12. Select "default-roles-master"
13. Select the "Themes" tab
14. Under "login theme", select "tdr" from the dropdown menu
15. Sign out (click "Admin" on the top right and select "Sign out")

Please see: https://github.com/nationalarchives/tdr-auth-server/blob/master/README.md#running-locally

### Update TDR Theme Locally

1. Rebuild the image locally and run. `docker build -t tdr-auth-server .`
2. Make necessary changes to the TDR theme (freemarker templates/sass/static resources)
3. Run following command from the root directory: `[root directory] $ npm run build-local --container_name=tdr-auth-server`
4. Refresh the locally running Keycloak pages to see the changes.
5. Repeat steps 3 to 5 as necessary.



## Flask App Configuration Details

Our application uses configuration values defined using [Flask Config classes](https://flask.palletsprojects.com/en/2.3.x/config/#development-production) to set up the application's settings and connect it to various services. The pattern we are using consists of a base config class, `BaseConfig`, which is where we specify any hardcoded values, and all other configurable values are defined as a property, for example:

```python
    @property
    def EXAMPLE_VARIABLE(self):
        return self._get_config_value("EXAMPLE_VARIABLE")
```

where `_get_config_value` is treated as an abstract method which is implemented in the child config classes that extend `BaseConfig`.

Hardcoded values:

- `SESSION_COOKIE_HTTPONLY`: Configure session cookies to be HTTP-only. Is `True`.
- `SESSION_COOKIE_SECURE`: Configure session cookies to be secure. Is `True`.
- `DEPARTMENT_NAME`: The name of the department.
- `DEPARTMENT_URL`: The URL of the department's website.
- `SERVICE_NAME`: The name of the service.

Properties configurable at runtime:

- `AWS_REGION`: The AWS region used for AWS services.
- `DB_PORT`: The port of the database to connect to.
- `DB_HOST`: The host of the database to connect to.
- `DB_USER`: The username of the database to connect to.
- `DB_PASSWORD`: The password of the database to connect to.
- `DB_NAME`: The name of the database to connect to.
- `DB_SSL_ROOT_CERTIFICATE`: The path of the database certificate to connect with.
- `KEYCLOAK_BASE_URI`: The base URI of the Keycloak authentication service.
- `KEYCLOAK_CLIENT_ID`: The client ID used for Keycloak authentication.
- `KEYCLOAK_REALM_NAME`: The name of the Keycloak realm.
- `KEYCLOAK_CLIENT_SECRET`: The client secret used for Keycloak authentication.
- `SECRET_KEY`: Secret key used for Flask session and security.
- `DEFAULT_PAGE_SIZE`: set value for no. of records to show on browse/search view.
- `DEFAULT_DATE_FORMAT`: set value to show date in specific format cross the application. i.e. "DD/MM/YYYY"
- `RECORD_BUCKET_NAME`: name of s3 bucket that holds all of the record objects themselves
- `FLASKS3_ACTIVE`: whether to fetch static assets from s3/Cloudfront rather than the usual `url_for`.
- `FLASKS3_CDN_DOMAIN`: CDN domain to fetch assets from if `FLASKS3_ACTIVE` is set to `True`
- `FLASKS3_BUCKET_NAME`: S3 bucket assets are uploaded to and served to Cloudfront from.
- `OPEN_SEARCH_HOST`: The host of the opensearch cluster to connect to.
- `OPEN_SEARCH_USERNAME`: The username of the opensearch cluster to connect to.
- `OPEN_SEARCH_PASSWORD`: The password of the opensearch cluster to connect to.
- `OPEN_SEARCH_CA_CERTS`: The path of the opensearch cluster certificate to connect with.
- `OPEN_SEARCH_TIMEOUT`: The timeout for api calls to the opensearch cluster.
- `OPEN_SEARCH_USE_SSL`: Whether to use SSL when connecting to OpenSearch (true/false). This is disabled when running docker in Github CI.
- `OPEN_SEARCH_VERIFY_CERTS`: Whether to verify SSL certificates when connecting to OpenSearch (true/false).

Calculated values:

- `SQLALCHEMY_DATABASE_URI`: The PostgreSQL database URI with format `postgresql+psycopg2://<DB_USER>:<DB_PASSWORD>@<DB_HOST>:<DB_PORT>/<DB_NAME>`.

We have two usable configs which extend `BaseConfig` for running the application:

- `EnvConfig` which implements `_get_config_value` so it reads from environment variables.
- `AWSSecretsManagerConfig` which implements `_get_config_value` so it reads from AWS Secrets Manager values.

When configuring `flask run` run the app created by `main_app.py`, as we do with the line `export FLASK_APP=main_app` in the `.flaskenv`, we can either use `EnvConfig` or `AWSSecretsManagerConfig` by setting `CONFIG_SOURCE` as either `ENVIRONMENT_VARIABLES` or `AWS_SECRETS_MANAGER` respectively. If using `AWSSecretsManagerConfig`, then you must also set `AWS_SM_CONFIG_SECRET_ID` which is the secret id of the Secrets Manager secret used to read in all the config values.

We also have a `TestingConfig` that extends `BaseConfig` which is only used for Flask tests as detailed below. Its implementation of  `_get_config_value` returns an empty string for all the configurable properties just so we don't need to worry about setting values in tests we don't care about them in. We may revisit this, as the fact that config vars are unnecessary in some tests that access them seems like a code smell that could be worth addressing; specifying them in any test that needs them and refactoring the code if we still find asserting anything about them unnecessary could be a better approach long term.
As well as the confgiurable values discussed above, we also hardcode the following on the `TestingConfig`:

- `TESTING` to `True` to disable error catching (further info [here](https://flask.palletsprojects.com/en/3.0.x/config/#TESTING)), and changes certain extension's logic as well as own on (e.g. disables forcing of https) to facilitate easier testing.
- `SECRET_KEY` to `"TEST_SECRET_KEY"` so that Flask sessions work in the tests.

### The .flaskenv file

In addition to the `.env` file discussed above, which can be created from template files, we have a `.flaskenv` file with Flask specific configuration values which is committed to the repo and we don't expect to change these.

### Environment loading

Both the `.env` and `.flask_env` are loaded automatically when we run the flask application as outlined in the following section, thanks to the use of `python-dotenv`. More information on Flask environment variable hierarchies can be found [here](https://flask.palletsprojects.com/en/2.3.x/cli/#environment-variables-from-dotenv).

## Metadata Store Postgres Database

The webapp is set up to read data from an externally defined postgres database referred to as the Metadata Store.

We currently use the python package, Flask-SQLAlchemy to leverage some benefits of the ORM (Object Relationship Mapping) it provides, making our queries using the python classes we create as opposed to explicit SQL queries.

The database connection is configured with the `SQLALCHEMY_DATABASE_URI` variable built up in the Flask Config.

### Database Infrastructure and Connection

The database is assumed to be a PostgreSQL database.

This could be spun up by PostgreSQL or from Amazon RDS, for example.

One thing to note is that our database connection's ssl mode is `verify-full` therefore your db instance must have a root certificate on its server, and you must have a copy of a leaf certificate signed by the root certificate in a location accessible by this flask webapp, specified by `DB_SSL_ROOT_CERTIFICATE`.

When choosing the configuration choice `AWS_SECRETS_MANAGER`, we assume the database is an RDS database with an RDS proxy sitting in front, in the same AWS account as the Secrets Manager and lambda and resides in a VPC which the lambda is in so that the webapp hosted in the lambda can communicate with it securely.

### Database Tables, Schema and Data

We do not define the database tables ourselves, nor write any information to the database, both of which are assumed to be handled externally. To leverage the use of the ORM we reflect the tables from the existing database with the following line in our Flask app setup.

`db.Model.metadata.reflect(bind=db.engine, schema="public")`

More info on relecting database tables can be found [here](https://flask-sqlalchemy.palletsprojects.com/en/3.1.x/models/#reflecting-tables).

Further, to this, we do define models and columns from the corresponding tables we do use in our queries we use so that when developing we will know what attributes are available but this has to be manually kept in sync with the externally determined schema through discussion with the maintainers of the Metadata Store database.

## Data management

We have a few functions in `data_management/opensearch_indexer` to index an opensearch cluster with data from a postgres database with the schema detailed above holding metadata and byte stream of the corresponding file content.
Depending on environment we have different levels of function to do this:

- independently with `data_management/opensearch_indexer/opensearch_indexer/index_file_content_and_metadata_in_opensearch.py`
- at AWS level where config options come from an AWS secretsmanager secret and the file stream is built from an s3 object with
`data_management/opensearch_indexer/opensearch_indexer/index_file_content_and_metadata_in_opensearch_from_aws.py`
- at AWS lambda level with s3 bucket and secret id determined on each run with `data_management/opensearch_indexer/opensearch_indexer/lambda_function.py`.

We also have a way to do this for all files in a postgres database with `data_management/opensearch_indexer/opensearch_indexer/index_all_in_db.py`.

To refresh metadata on existing OpenSearch documents without downloading files or re-extracting their text, run the AWS indexer with `INDEXER_TYPE=METADATA`. It updates all consignments found in the record bucket using partial document updates. Set `METADATA_KEY` to a top-level OpenSearch field (for example, `consignment_transfer_complete_date`) to update only that field; leave it unset to refresh all metadata fields.

Set `OPENSEARCH_MAX_REQUESTS_PER_SECOND` to a positive number to cap OpenSearch requests during full or metadata re-indexing; it is unlimited when unset.

## DRI to AYR data migration

The DRI-to-AYR pipeline reads DRI record JSON and digital files, builds AYR
Metadata Store (MDS) CSVs, identifies file formats with DROID, and submits a
completed package to the DDT hand-off. It is an AWS-backed batch pipeline, not
a feature of the Flask web application.

The code for each stage is in
[`data_management/dri_to_ayr_data_migration/`](data_management/dri_to_ayr_data_migration/):

| Component | Responsibility |
| --- | --- |
| `series_coordinator` | Discovers records for a series, applies configured metadata exclusions, groups records into consignments, creates tracking records, and queues work. |
| `worker` | Fetches a record and its selected digital file, copies the file to the migration data area, converts record/file details into MDS CSVs, stages the CSVs, and queues DROID. |
| `droid` | Runs DROID against each copied file, stages format-identification metadata, and marks file processing complete. |
| `finaliser` | When all tracked files are complete, validates and combines the staged CSVs, creates the final package, and publishes the DDT hand-off notification. |
| `consignment_rerunner` | Reprocesses an existing tracked consignment after resetting its tracking state and removing its previous staged and output files. |

### Normal migration flow

1. **Start a series run with the coordinator.** It reads the requested series'
   DRI JSON records, applies `SKIP_METADATA` exclusions when configured, and
   groups records by their DRI consignment identifier. Records without one are
   placed into deterministic synthetic consignments, split according to
   `MAX_FILES_PER_FAKE_CONSIGNMENT` (default: 2,000 files). The coordinator
   records the run and expected file counts in DynamoDB, then queues one worker
   message per included file.
2. **Generate and stage metadata.** Workers fetch the record JSON and matching
   digital file, copy the file to the migration data location, generate the
   MDS CSV rows, and upload them to the staging location. Shared Body and
   Series CSVs and a Consignment CSV are included on the appropriate first
   worker messages; file-specific and file-metadata CSVs are generated per
   file.
3. **Identify formats and track completion.** DROID processes the copied file,
   writes its format-identification metadata, and atomically marks that file
   complete while incrementing the consignment's completed-file count. When
   the count reaches the expected count, tracking moves through
   `READY_TO_FINALISE` and a finaliser message is sent.
4. **Build and hand off the package.** The finaliser takes a lock on the
   consignment, checks the staged inputs, merges the shared and
   consignment-specific CSVs, creates the final metadata package and checksum
   files, uploads the output, and publishes the DDT-prepared notification. On
   success, tracking records `SENT_TO_DDT`.

The worker-generated files include `AYR-body-metadata.csv`,
`AYR-series-metadata.csv`, `AYR-consignment-metadata.csv`, `AYR-file.csv`,
`AYR-file-metadata.csv`, and `AYR-av-metadata.csv`. DROID adds the
file-format-identification metadata, and the finaliser creates the manifest
and checksum alongside the final package. CSV column contracts are defined in
[`csv_schema.py`](data_management/dri_to_ayr_data_migration/csv_schema.py);
the transformations are implemented in
[`worker/dri_to_ayr_csv.py`](data_management/dri_to_ayr_data_migration/worker/dri_to_ayr_csv.py).

The main tracking states are `PENDING`/`COMPLETE` for files and
`STAGING` → `READY_TO_FINALISE` → `FINALISING` → `SENT_TO_DDT` for consignments.
They are persisted in the configured DynamoDB tracking table and are used to
make queue retries safe. A worker or DROID message can be retried without
counting an already-completed file twice. SQS-triggered handlers report failed
records so the queue can retry them; inspect the corresponding function logs
and tracking state when a run is not progressing.

### Starting, resuming, and rerunning work

In the deployed environment, start a new run by running the
`series_coordinator` task with `SERIES` set to the series to process. The
coordinator generates a `runId` and includes it in its result/log output. To
resume an existing run, supply that same ID using `RUN_ID`; the coordinator
checks that it belongs to the series and that the run's fake-consignment limit
and metadata exclusions still match. The coordinator allows only one run
marker per series, so resume that run rather than starting a duplicate.

To reprocess one consignment already sent to DDT after fixing an issue, invoke
the `consignment_rerunner` for that consignment; there is no need to rerun the
whole series. Use an event shaped like this:

**Before starting or retrying a rerun, ensure that work for the consignment is
quiescent:** no worker, DROID, finaliser, or coordinator invocation is running
or can still deliver a delayed or retried message for it. An apparently empty
queue does not establish this on its own. The pipeline does not isolate
successive attempts, so an old in-flight job could otherwise write stale
objects or complete files during the rerun. Use the approved operational
procedure to establish quiescence, and do not run two rerunners concurrently.

```json
{
  "runId": "<existing-run-id>",
  "series": "<series-name>",
  "consignmentReference": "<consignment-reference>",
  "reason": "Optional explanation",
  "triggeredBy": "Optional operator identifier"
}
```

The rerunner resets file statuses and the completed count, clears old
finaliser/publication markers, removes the consignment's previous staging and
output objects, and then queues worker messages. DROID can consequently
complete the files and trigger a new finalisation. Files shared across
consignments are not removed by the consignment-scoped cleanup.
The worker, DROID and finaliser use their normal tracking-state checks because
tracking has already been reset; there is no force override.

DynamoDB transactions allow at most 100 actions. The rerunner resets up to 99
files and the consignment in one transaction. For larger consignments it first
sets `RERUN_PREPARING`, resets files in batches, then atomically returns the
consignment to `STAGING` and clears its completion markers. This intermediate
state prevents DROID from completing a partially reset consignment. A failed
reset does not queue workers. After a failure, establish quiescence again and
resolve the cause before invoking the same event again. A retry restarts the
rerun from scratch: it resets every file, repeats cleanup, and queues all
files again, discarding any partial progress. The rerunner accepts
`SENT_TO_DDT`, `STAGING` and `RERUN_PREPARING` consignments; for other states,
including `FINALISING`, inspect the state and follow the operational procedure.

### Running the coordinator and tests

Run the coordinator only in an environment configured with the required AWS
access and pipeline resources, and with its dependencies installed from
`series_coordinator/requirements.txt`. From the repository root, the same
entry point used by its container can be run directly when that runtime
configuration is available:

```shell
SERIES="<series-name>" python data_management/dri_to_ayr_data_migration/series_coordinator/main.py
```

Add `RUN_ID="<existing-run-id>"` to resume rather than start a new run. Do not
put credentials, secret values, account-specific resource identifiers, bucket
names, queue URLs, or production event payloads in this README or in source
control. Obtain environment-specific deployment, access, and operational
procedures from the approved internal runbook/Confluence documentation.

Run the DRI-to-AYR tests from the repository root with:

```shell
make test-dri-to-ayr
```

This runs the suite in its Docker test environment, including the DROID
integration tests. The image is built automatically the first time and reused
for subsequent runs; Python test dependencies are installed in the image
rather than reinstalled each time the test container starts. If you change the
test Dockerfile or its requirements, rebuild it explicitly with
`make build-dri-to-ayr-tests`, then run `make test-dri-to-ayr` again.

The tests cover coordinator grouping and tracking, CSV generation, worker and
DROID behavior, finalisation, and consignment reruns. For deployed runs, use
the approved operational procedures for permissions and configuration, and
monitor the coordinator, worker, DROID, and finaliser logs alongside the
tracking-table statuses and queue retries.

## Python image dependencies

Edit `requirements.in` and regenerate the adjacent `requirements.txt` using
pip-tools 7.6.2 in the corresponding Dockerfile's base image. For example,
from the requirements directory, replace `<base-image>` with that image:

```shell
docker run --rm -v "$(pwd):/work" -w /work --entrypoint sh "<base-image>" -c \
  'python -m pip install pip-tools==7.6.2 && pip-compile --no-emit-index-url --output-file=requirements.txt requirements.in'
```

Renovate also updates these lockfiles.

## Updating the Opensearch Index & Generating a new Snapshot

The OpenSearch index used by the local stack and by CI is restored from the snapshot committed in `local_services/snapshots/`. When the test data changes, that snapshot needs regenerating so it matches the postgres data in `dev-data.sql`.

### When to update the snapshot

Update the snapshot when:

- Test data changes in `dev-data.sql`
- New test files are added to `local_services/files/`
- Indexing logic changes

### Prerequisites

- The stack is running (`make start`) and its postgres database has been loaded from the current `dev-data.sql`. If you have changed `dev-data.sql`, run `make stop` and then `make start` so the database is rebuilt from it.

### Steps

#### 1. Ensure RustFS has all the test files

```bash
# Check that the rustfs-init service ran successfully
docker logs da-ayr-beta-webapp-rustfs-init-1

# If needed, manually trigger the file upload
docker compose --env-file .docker.env -f docker-compose.yml up -d --force-recreate rustfs-init
```

#### 2. Run the indexer

```bash
# Index all consignments from the database
docker exec webapp python -m data_management.opensearch_indexer.opensearch_indexer.index_all_consignments
```

Use `python` directly rather than `poetry run` — the webapp container installs its dependencies system-wide, so `poetry run` will try to create an empty virtualenv and fail to import them.

Some consignments may report a text extraction failure for individual files; check the summary printed at the end of the run to make sure that is expected.

#### 3. Verify indexing

```bash
# Check the document count
curl "http://localhost:9200/documents/_count"

# List all consignments
curl -s "http://localhost:9200/documents/_search?size=0" \
  -H 'Content-Type: application/json' \
  -d '{"aggs": {"consignments": {"terms": {"field": "consignment_reference.keyword", "size": 100}}}}'
```

#### 4. Create the snapshot

```bash
./local_services/create_opensearch_snapshot.sh
```

This deletes the existing snapshot (named `1`) and replaces it with one of the current `documents` index.

#### 5. Verify the snapshot

```bash
# List the snapshot contents
curl "http://localhost:9200/_snapshot/my-fs-repository/1"

# Check the snapshot files exist
ls -l local_services/snapshots/
```

#### 6. Commit the snapshot

```bash
# Stage all snapshot changes (including the removal of the old snapshot files)
git add -A local_services/snapshots/

# Commit
git commit -m "Updated OpenSearch snapshot with latest indexed data"
```

### Quick reference

Re-index and regenerate the snapshot without rebuilding anything:

```bash
docker exec webapp python -m data_management.opensearch_indexer.opensearch_indexer.index_all_consignments
./local_services/create_opensearch_snapshot.sh
curl "http://localhost:9200/documents/_count"
```

If you have changed the webapp's dependencies and need to rebuild the image first, run `make setup` before `make start`.

## Testing

Test the behavior of the layer under test:

- Route and template tests should assert user-visible semantics and stable HTML structure, such as labels, values, ordering, and whether content is present. Avoid coupling them to presentation-only classes.
- Assert class names where they are an application contract, such as a JavaScript hook or a class with a tested styling effect.
- Cover layout, wrapping, responsive behavior, and other visual contracts with component, browser, or visual regression tests rather than inferring them from class names in route tests.

This keeps routine markup or styling refactors from breaking unrelated behavior tests while retaining focused coverage for visual and interactive behavior.

### Unit and Integration tests

For running flask app tests, we have the `client` fixture which uses the `app` fixture which utilises `TestingConfig` as discussed above.

To run the unit and integration tests you can run:

```shell
python -m pytest app/tests --cov=app --cov-report=term-missing --cov-branch -vvv
```

This also will generate a test coverage report.

The OpenSearch browse integration tests create and remove a uniquely named
temporary index. To run them against a reachable OpenSearch instance:

```shell
OPENSEARCH_INTEGRATION_URL=http://localhost:9200 \
  poetry run pytest -vvv app/tests/test_browse_records_opensearch_integration.py
```

For the data_management tests there is a Dockerfile that sets up a local postgres instance to be used as a database.

To run tests for the opensearch_indexer you can run the command:

```shell
docker compose -f docker-compose.test.yml up --abort-on-container-exit --exit-code-from opensearch_indexer_tests
```

#### Mocking user permissions in tests

We have 2 fixtures used for mocking a user and their permissions in our non end to end, flask tests:

- `mock_standard_user`
- `mock_all_access_user`

which can be called like

`mock_standard_user(client, "foo")`

`mock_all_access_user(client)`

respectively.

These mock the `get_user_groups` permissions helper which abstracts away the external api call to keycloak, which we do not want to call in our non end to end tests.

- `mock_standard_user` gives the user and results in an AYRUser where:
  - `can_access_ayr`: True
  - `is_standard_user`: True
  - `is_all_access_user`: False
  - `transferring_bodies`: same list as pass in as second arg to mock_standard_user

- `mock_standard_user` gives the user and results in an AYRUser where:
  - `can_access_ayr`: True
  - `is_standard_user`: False
  - `is_all_access_user`: True
  - `transferring_bodies`: None

### End-To-End Tests

We have a separate End To End suite of [Playwright](https://playwright.dev/python/docs/intro) tests in the `e2e_tests/` directory. These are also written in python and use the `pytest-playwright` `PyPi` package to run the tests as specified in the poetry dependencies.

In addition to installing the package, before you run the tests for the first time on your machine, you will need to run `playwright install` to install the required browsers for the end-to-end tests.

**Recent improvements to E2E testing infrastructure:**
- **Enhanced Visual Regression Testing**: Updated visual regression test suite to use PNG files
- **CI/CD Integration**: Added automated E2E test execution in GitHub Actions on push to PRs

Before running our Playwright tests,

- `AYR_AAU_USER_USERNAME`
- `AYR_AAU_USER_PASSWORD`
- `AYR_STANDARD_USER_USERNAME`
- `AYR_STANDARD_USER_PASSWORD`

set environment variables with appropriate test user credentials for the instance you want to test. When encountering any issues around getting the environment variables to be picked up by the e2e tests, exporting them manually should remediate it.

Note: a `.env.e2e_tests.template` file has been provided, which you can then `cp .env.e2e_tests.template .env.e2e_tests`, then fill, and then source `source .env.e2e_tests`

You can then run all of our Playwright tests against an instance, localhost for example, by running:

```shell
pytest e2e_tests/ --base-url=https://localhost:5000
```

You can swap out the base-url for another if you want to run the tests against another instance of the application.

To enable this flexibility we suggest any Playwright tests added to the repo use relative paths when referring to urls of the application itself.

In addition, we recommend that any tests that have dependencies on data, do not make assumptions about any particular database or instance involved, and instead do the test data set up and teardown as part of the test suite.

### Visual regression E2E tests

**Updated Visual Regression Testing Setup:**

Visual regression testing has been updated with improved containerisation and automation. The tests now use PNG format for better consistency and performance across different environments.

In order to ensure a consistent and stable testing environment, we make use of a [Docker](https://www.docker.com/products/docker-desktop/) image (and subsequently container) that is defined in structure inside of `e2e_tests/Dockerfile`.

Ensure there is an .env.e2e_tests with the following values:

```shell
AYR_AAU_USER_USERNAME=testuser
AYR_AAU_USER_PASSWORD=password123
AYR_STANDARD_USER_USERNAME=testuser
AYR_STANDARD_USER_PASSWORD=password123
KEYCLOAK_BASE_URI=http://127.0.0.1:8080
KEYCLOAK_CLIENT_ID=ayr-beta
KEYCLOAK_REALM_NAME=tdr
KEYCLOAK_CLIENT_SECRET=test-client-secret
```

Then build the image using:

```shell
cd e2e_tests && docker build -t e2e_tests .
```

The tests can then be run from the root directory using:

```shell
docker run --rm --env-file ../.env.e2e_tests --network=host -v "$(pwd)":/e2e_tests e2e_tests
```

To run for all browsers the following command can be used:

```shell
docker run --rm --env-file ../.env.e2e_tests --network=host -v "$(pwd)":/e2e_tests -e BROWSERS=chromium,firefox,webkit e2e_tests
```

Whilst the Docker container is running, snapshots of visual regression for pages that have been modified will be automatically saved inside of `e2e_tests/snapshots/desktop` and `e2e_tests/snapshots/mobile`.

### Useful playwright pytest run modes

#### browser

- To run the tests on specific browsers, as long as they have been installed already with `playwright install` you can add as many `--browser` flags as you want, e.g.

`pytest e2e_tests/ --base-url=https://localhost:5000 --browser chromium --browser firefox --browser webkit`

will run all the tests against `chromium`, `firefox` and `webkit`

#### headed

- To view the browser when the tests are running, you can add the `--headed` flag, e.g.

`pytest e2e_tests/ --base-url=https://localhost:5000 --headed`

#### PWDEBUG

- To utilise the playwright debugger, you can set the `PWDEBUG=1` environment variable, e.g.

`PWDEBUG=1 poetry run pytest e2e_tests/test_search.py --base-url=https://localhost:5000 --headed`

1. individual tests in file with multiple tests (use -k):
poetry run pytest e2e_tests/test_record_metadata.py -k test_page_title_and_header --base-url=https://localhost:5000 --headed

### Generate playwright tests using GUI

Run `poetry run playwright codegen https://localhost:5000 --ignore-https-errors` to spin up a browser instance which you can interact with, where each interaction will be captured as a pytest playwright line, which builds out a test skeleton file for you to add assertions to.

### When to add an E2E Tests?

End to end tests have prod and cons, such as the following:

Pros:

- Testing Real User Flows
- Complex User Scenarios (such as sign in flows)

Cons:

- Execution Time
- Harder to debug errors

Therefore we should try to add them sparingly on critical workflows.

### E2E Tests (Progressive Enhancement Support)

E2E Tests by default run without JavaScript & CSS.

To enable JavaScript to run during E2E Tests the flag `java_script_enabled` should be set to True within conftest.py.

To enable a test to run with CSS ensure each test is prefixed with with the term `test_css_test_name`.

e.g.:

`
def test_css_has_title(page: Page):
`

### Performance Tests

Performance tests have been set up with Locust: https://github.com/locustio/locust

The following ENV Vars are required:

- CERT_PATH=False
- AYR_AAU_USER_USERNAME=""
- AYR_AAU_USER_PASSWORD=""
- KEYCLOAK_AUTH_URL="https://example.co.uk/realms/realm-name/protocol/openid-connect/token"
- KEYCLOAK_CLIENT_ID=""
- KEYCLOAK_CLIENT_SECRET=""

1. Run the flask app on a specific environment LOCAL / INT / TEST
2. Ensure Locust is installed with `pip install locust`
3. Run locust with the following command: `locust --host=https://127.0.0.1:5000`
4. Access locust via the provided URL and start a new test with the required amount of users

### Accessibility Tests

Accessibility tests have been set up with Lighthouse CI: https://github.com/GoogleChrome/lighthouse-ci

The following ENV Vars are required (same Keycloak auth inputs as performance tests):

- AYR_AAU_USER_USERNAME=""
- AYR_AAU_USER_PASSWORD=""
- KEYCLOAK_AUTH_URL="https://example.co.uk/realms/realm-name/protocol/openid-connect/token"
- KEYCLOAK_CLIENT_ID=""
- KEYCLOAK_CLIENT_SECRET=""

1. Run the flask app on a specific environment LOCAL / INT / TEST so it is available at `https://localhost:5000`
2. Ensure local services (Keycloak/OpenSearch/etc.) are running for the target environment
3. Ensure npm dependencies are installed with `npm install`
4. Run Lighthouse CI with `npm run lighthouse:ci`

The `lighthouse:ci` script signs into AYR via Keycloak in a headless browser, extracts the authenticated session cookies, and passes them to Lighthouse for the URLs defined in `lighthouserc.js`.


### Storybook

Storybook is a powerful frontend tool that allows us to design, build and organise UI components or screens in isolation from the rest of the application. Because we make use of Jinja2 and its macro features, all of which are normally server-side rendered, we first pre-render each UI component (and its variations) using Jinja2 utilities into raw HTML, then configure Storybook to display them using its configuration and `*.stories.js` format.

To first get started, make sure all NPM packages are installed and application styles are built, then run

```npm run prestorybook```

in order to build all of the raw HTML for each component, to start Storybook then run

```npm run storybook```

All of the pre-rendering logic lives inside `storybook/render_macros.py`, including the list of macros and each variation of a macro that needs to be rendered. The naming convention for a html file of a rendered component is just the name of the component itself, in kebab case, any other variation of the macro has an extension added in the form of `-<variation name>`.

## Logging

### Configuration

The application logger configuration is detailed in `setup_logging` in `app/logger_config.py`.

This config includes:

- a formatter specifying request-specific information such as the remote address and URL when a request context is available
- setting the logging level to `INFO`.

`setup_logging` is called during the initialization of the Flask app.

### Usage
We use two loggers in this application:

- app_logger for application-related logs
- audit_logger for audit-specific logs

Both are attached to the Flask app instance for easy access across the app. Since we define routes using blueprints instead of directly on the app, we access these loggers through Flask’s current_app.

To use these loggers in your code, import current_app from Flask:

```python
from flask import current_app
```

Then, call the appropriate logger as follows:

```python
current_app.app_logger.info('Some info message')
current_app.app_logger.debug('Some debug message')
current_app.app_logger.warning('Some warning message')
current_app.app_logger.error('Some error message')

current_app.audit_logger.info('Some info message')
current_app.audit_logger.debug('Some debug message')
current_app.audit_logger.warning('Some warning message')
current_app.audit_logger.error('Some error message')
```

### Output

The logs from the webapp, when used as above are output as a stream to stdout in the following format:

LOG ENTRY for a page view using the @log_page_view decorator:

```sh
START RequestId: 4e2b263b-fc27-4db2-b87e-867fc4596e69 Version: $LATEST

[DEBUG]	2024-12-11T12:43:26.106Z	4e2b263b-fc27-4db2-b87e-867fc4596e69	host found: [test-url]

{
    "log_type": "audit_logger",
    "timestamp": "2024-12-11 12:43:26,106",
    "level": "INFO",
    "remote_addr": "13.42.156.7",
    "url": "test-url",
    "event": "api_request",
    "user_id": "anonymous",
    "route": "/callback",
    "method": "GET",
    "caller_function": "callback",
    "caller_module": "app.main.routes"
}

{
    "event": "api_request",
    "user_id": "anonymous",
    "route": "/callback",
    "method": "GET",
    "caller_function": "callback",
    "caller_module": "app.main.routes"
}


END RequestId: 4e2b263b-fc27-4db2-b87e-867fc4596e69
```

LOG ENTRY for an Error
```
[2023-12-15 15:40:14,119] 127.0.0.1 requested https://localhost:5000/logger_test?log_level=error
ERROR in routes: Some error
```

### Extensions and package logs

Some of the Flask extensions used,as detailed in the Features section below, may produce their own logs and may have their own configuration and format different to the above.

### Testing logs

With pytest we can assert the logs we expect to be written by utilising pytest's inbuilt `caplog` fixture.

## Features

Please refer to the specific packages documentation for more details. Details can be found in the [pytest logging documentation](https://docs.pytest.org/en/7.1.x/how-to/logging.html#how-to-manage-logging).

### Forms generation and validation

Uses [Flask WTF](https://flask-wtf.readthedocs.io/en/stable/) and [WTForms](https://wtforms.readthedocs.io) to define and validate forms. Forms are rendered in your template using regular Jinja syntax.

### Form error handling

If a submitted form has any validation errors, an [error summary component](https://design-system.service.gov.uk/components/error-summary/) is shown at the top of the page, along with individual field [error messages](https://design-system.service.gov.uk/components/error-message/). This follows the GOV.UK Design System [validation pattern](https://design-system.service.gov.uk/patterns/validation/) and is built into the base page template.

### Flash messages

Messages created with Flask's `flash` function will be rendered using the GOV.UK Design System [notification banner component](https://design-system.service.gov.uk/components/notification-banner/). By default the blue "important" banner style will be used, unless a category of "success" is passed to use the green version.

### HTTP security headers

Uses [Flask Talisman](https://github.com/GoogleCloudPlatform/flask-talisman) to set HTTP headers that can help protect against a few common web application security issues.

- Forces all connections to `https`, unless running with debug enabled or in testing. Note: This seems to not be working when running the local development with a SSL certificate as discussed [above](###set-up-ssl-certificate)
- Enables [HTTP Strict Transport Security](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Strict-Transport-Security).
- Sets Flask's session cookie to `secure`, so it will never be set if your application is somehow accessed via a non-secure connection.
- Sets Flask's session cookie to `httponly`, preventing JavaScript from being able to access its content.
- Sets [X-Frame-Options](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/X-Frame-Options) to `SAMEORIGIN` to avoid [clickjacking](https://en.wikipedia.org/wiki/Clickjacking).
- Sets [X-XSS-Protection](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/X-XSS-Protection) to enable a cross site scripting filter for IE and Safari (note Chrome has removed this and Firefox never supported it).
- Sets [X-Content-Type-Options](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/X-Content-Type-Options) to prevent content type sniffing.
- Sets a strict [Referrer-Policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Referrer-Policy) of `strict-origin-when-cross-origin` that governs which referrer information should be included with requests made.

### Content Security Policy

A strict default [Content Security Policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/CSP) (CSP) is set using [Flask Talisman](https://github.com/GoogleCloudPlatform/flask-talisman) to mitigate [Cross Site Scripting](https://developer.mozilla.org/en-US/docs/Web/Security/Types_of_attacks#cross-site_scripting_xss) (XSS) and packet sniffing attacks. This prevents loading any resources that are not in the same domain as the application.

The scripts and styles in the Content Security Policy (CSP) for Universal Viewer related code are all pre-defined in the config, whilst those referring to the objects in s3 are built dynamically from the other S3 Bucket related config values already set.

### Response compression

Uses [Flask Compress](https://github.com/colour-science/flask-compress) to compress response data. This inspects the `Accept-Encoding` request header, compresses using either gzip, deflate or brotli algorithms and sets the `Content-Encoding` response header. HTML, CSS, XML, JSON and JavaScript MIME types will all be compressed.

## Support

This software is provided _"as-is"_ without warranty. Support is provided on a _"best endeavours"_ basis by the maintainers and open source community.

Please see the [contribution guidelines](CONTRIBUTING.md) for how to raise a bug report or feature request.


## MDS Test Data Generator

This tool generates test data for AYR development and performance testing by:

1. Creating test files across a range of document formats (PDF, DOCX, DOC, PPTX, PPT, XLSX, XLS, CSV, RTF, ODT, TIF, PNG, JPG, EPUB, TXT, WK1, WK4, WP, XML)
2. Adding metadata to a PostgreSQL database
3. Uploading files to S3-compatible storage (RustFS in local development)
4. Indexing files in OpenSearch

## Prerequisites

Before running the tool, ensure the following environment variables are set (usually via `.env`):

- `RUSTFS_ROOT_USER` – your RustFS user
- `RUSTFS_ROOT_PASSWORD` – your RustFS password
- `AWS_ENDPOINT_URL` – the S3-compatible endpoint (e.g., http://localhost:9000)
- `RECORD_BUCKET_NAME` – the name of the bucket used for test files

Example `.env`:

```env
RUSTFS_ROOT_USER=
RUSTFS_ROOT_PASSWORD=
AWS_ENDPOINT_URL=http://localhost:9000
RECORD_BUCKET_NAME=test-record-download
```

## To Run

Pass `--num-{ext}` arguments to specify how many files of each type to create:

```
python local_services/mds_data_generator/mds_test_file_importer.py --num-pdf 5 --num-tif 5
```

If no arguments are passed, the script will default to **1 file of every supported type** (19 files total). To import a specific set of formats only, pass explicit counts and set others to 0:

```
python local_services/mds_data_generator/mds_test_file_importer.py --num-pdf 5 --num-docx 3 --num-tif 0
```

## New files

AYR 25_G85D3R.png : iPRES 2025 Bake Off google drive  [link](https://drive.google.com/drive/folders/1fyyoupWHtqAAV0Woq0XFPNhxEfG7kdFC)
AYR 25_6YTFTC.jpg : iPRES 2025 Bake Off google drive  [link](https://drive.google.com/drive/folders/1fyyoupWHtqAAV0Woq0XFPNhxEfG7kdFC)
AYR 25_VCT56L.tif  : iPRES 2025 Bake Off google drive [link](https://drive.google.com/drive/folders/1iyH31dpkdQclDAUuBuvRZJukSx-YNSPu)
AYR 25_UYT6DV.xlsx: Part of the data from iPRES 2025 Bake Off google drive  [link](https://docs.google.com/spreadsheets/d/1eCvJJF8M3175CK0OExW-tem9bU4Ndmyy/edit?gid=606401880#gid=606401880)

AYR 25_VTC9WP.xls : Part of the data from iPRES 2025 Bake Off google drive  [link](https://docs.google.com/spreadsheets/d/1eCvJJF8M3175CK0OExW-tem9bU4Ndmyy/edit?gid=606401880#gid=606401880)

AYR 25_KTV6RM.csv : Part of the data from iPRES 2025 Bake Off google drive  [link](https://docs.google.com/spreadsheets/d/1eCvJJF8M3175CK0OExW-tem9bU4Ndmyy/edit?gid=606401880#gid=606401880)

AYR 25_ZB33RH.wk1 : Three pages of calendar dates
AYR 25_ZB33RK.wk4 : Three pages of calendar dates

AYR 25_ZDC8J4.docx  : Pages with "The quick brown fox jumps over the lazy dog" text
AYR 25_ZFW6DB.doc   : Pages with "The quick brown fox jumps over the lazy dog" text
AYR 25_ZDKL26.pdf   : Pages with "The quick brown fox jumps over the lazy dog" text
AYR 25_DNI76K.txt   : Pages with "The quick brown fox jumps over the lazy dog" text
AYR 25_ZJ56LA.rtf   : Pages with "The quick brown fox jumps over the lazy dog" text
AYR 25_ZG8SKW.pptx  : Slides with "The National Archives" and "PAGE number"
AYR 25_Z95P37.ppt   : Slides with "The National Archives" and "PAGE number"
AYR 25_Z9P523.wp    : Pages with "The quick brown fox jumps over the lazy dog" text
