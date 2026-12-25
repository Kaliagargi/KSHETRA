# Put Kshetra online

Nothing here has been run yet. The files were checked with a pretend AWS, so expect to fix small
things the first time. Expected cost: about $15 a month. Warnings are sent at $10 and $15 in a
month, and at $75 in a year. Work in the Mumbai region, `ap-south-1`.

You need the [AWS CLI](https://aws.amazon.com/cli/) signed in, Terraform 1.11 or newer, Docker and
`jq`. On Windows, run the commands in WSL or Git Bash. Never put an AWS key in this repository.

## First time

**1. A private place for Terraform's notes.** They contain secrets. Pick a name nobody has used.

```
aws s3api create-bucket --bucket YOUR-STATE-BUCKET --region ap-south-1 \
  --create-bucket-configuration LocationConstraint=ap-south-1
aws s3api put-public-access-block --bucket YOUR-STATE-BUCKET --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-versioning --bucket YOUR-STATE-BUCKET --versioning-configuration Status=Enabled
```

**2. The database.** Terraform cannot yet make this kind of Aurora database, so two commands do.

```
aws rds create-db-cluster --db-cluster-identifier kshetra --engine aurora-postgresql \
  --with-express-configuration
aws rds wait db-cluster-available --db-cluster-identifier kshetra
aws rds modify-db-cluster --db-cluster-identifier kshetra --apply-immediately \
  --serverless-v2-scaling-configuration MinCapacity=0,MaxCapacity=2,SecondsUntilAutoPause=300 \
  --backup-retention-period 7 --deletion-protection
aws rds describe-db-clusters --db-cluster-identifier kshetra \
  --query 'DBClusters[0].[Endpoint,DbClusterResourceId,EngineVersion,ServerlessV2ScalingConfiguration]'
```

Check that the last answer shows a smallest size of 0. Otherwise the database never sleeps and
costs about $66 a month.

**3. Settings.** In `infra/`, copy `pilot.example.tfvars` to `pilot.tfvars` and fill it in with the
address and id from step 2. The model question is explained under "The model" below.

**4. The image stores, then the first images.** Lambda needs the images before it can exist.

```
cd infra
terraform init -backend-config="bucket=YOUR-STATE-BUCKET"
terraform apply -var-file=pilot.tfvars -target=aws_ecr_repository.program
cd ..
STORE=$(aws sts get-caller-identity --query Account --output text).dkr.ecr.ap-south-1.amazonaws.com
aws ecr get-login-password | docker login --username AWS --password-stdin "$STORE"
infra/push-images.sh "$STORE" first
```

The programs use ARM processors, so building them on an ordinary laptop is slow.

**5. Everything else.** Read the plan before you type yes.

```
cd infra && terraform apply -var-file=pilot.tfvars
```

AWS then sends an email; confirm it, or no alarm will reach you.

**6. The tables, the website's files and a first check.**

```
eval "$(terraform output -json github_variables | jq -r 'to_entries[] | "export \(.key)=\(.value)"')"
cd .. && infra/release.sh first
```

**7. The first admin.** The password is shown once.

```
curl -so rds.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
cat rds.pem /etc/ssl/certs/ca-certificates.crt > ca.pem   # on a Mac: /etc/ssl/cert.pem
eval "$(terraform -chdir=infra output -raw api_settings)"
export AWS_REGION=ap-south-1 DATABASE_SSL_ROOT_CERT=ca.pem
uv run python -m kshetra.manage add-user kshetra_admin admin "Kshetra admin"
```

The admin makes all other logins inside the app.

**8. Keys for satellite images and web search,** if you have them. For each one:

```
aws ssm put-parameter --overwrite --type SecureString \
  --name /kshetra/worker/langsearch_api_key --value "$(read -rsp 'Key: ' key; echo "$key")"
```

The other two are `copernicus_client_id` and `copernicus_client_secret`. Programs read them when
they start, so make a release afterwards.

**9. Check the limit on running programs.** New AWS users can start with a low one.

```
aws lambda get-account-settings --query AccountLimit.ConcurrentExecutions
```

It should be at least 10. Ask for more under Service Quotas if it is lower.

**10. Practise a restore before the first farmer logs in** (see below).

## The model

Online, the worker refuses a model that is not signed. `models/v0.1` is not signed, because it has
not passed the release gates. A person who has read its model card can still allow it for the pilot
with `allow_unsigned_model = true` in `pilot.tfvars`. The app then keeps showing "Experimental
estimate" on every result.

## A new version

`infra/push-images.sh "$STORE" <new tag>`, then `infra/release.sh <new tag>`. The script stops if an
image has a critical security flaw. It changes the tables first, tries the new programs while
everyone is still on the old ones, moves over, and goes back by itself if errors start in the next
10 minutes.

The **Release** workflow in GitHub does the same without a laptop. To use it:

- Make an environment called `pilot` under Settings, Environments, with yourself as required
  reviewer, and add the values from `terraform output github_variables` as its variables.
- GitHub shows the button to start it only for workflows on the default branch. Until this branch
  is merged there, use the two commands above.

After changing settings with Terraform, make a release too. Until then the old settings stay live.

## Go back by hand

Programs: for each of `kshetra-web`, `-api`, `-worker` and `-planner`:

```
aws lambda list-versions-by-function --function-name kshetra-api --query 'Versions[].Version'
aws lambda update-alias --function-name kshetra-api --name live --function-version OLD
```

Data: this makes a second database from any minute of the last 7 days. The live one is untouched.

```
aws rds restore-db-cluster-to-point-in-time --source-db-cluster-identifier kshetra \
  --db-cluster-identifier kshetra-restored --restore-to-time 2027-01-15T06:00:00Z
```

A restored database has a new address and id. Put them in `pilot.tfvars`, apply, and release. Find
out during practice whether AWS needs more options for this kind of database, and write them here.

## When an alarm comes

| Alarm | Look at |
|---|---|
| `api-errors`, `api-slow` | Log group `/kshetra/api` |
| `jobs-waiting`, `jobs-failed`, `sources-failing` | Log group `/kshetra/worker`; failed jobs wait 14 days in `kshetra-jobs-failed` |
| `no-daily-plan` | Log group `/kshetra/planner`. It also fires on the first day. |
| `database-awake` | Whether something keeps asking the API, such as a page left open |
| `api-refused` | Someone calls the API without going through the link |

## The free weather limit

Open-Meteo allows 10,000 requests a day for each internet address. The pilot needs far fewer, but
AWS programs share addresses with other people's programs, who can use the limit up. This happened
in our own test on 25 December 2026. So the daily update runs at 5:40 AM, just after the count
restarts, and an answer up to two days old is used when the service refuses. If `sources-failing`
still comes often, use Open-Meteo's paid plan or add a second weather source.

## Remove everything

Export what you need first. Turn off the protections on the database, the login pool and the
`app_data` key, empty the two buckets, then run `terraform destroy` and delete the database.
