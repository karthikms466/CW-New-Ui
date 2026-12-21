$ErrorActionPreference = 'Stop'
$profileName = 'VRIO_AWS_ADMINISTRATOR-092457723885'
$root = Split-Path -Parent $PSScriptRoot

npm run build --prefix $root
if ($LASTEXITCODE -ne 0) { throw 'build failed' }

aws s3 sync "$root\dist" 's3://contextweave.vriodigital.ai/dist' --delete --profile $profileName
aws cloudfront create-invalidation --distribution-id EJW3IPXHD8GQW --paths '/*' --profile $profileName
