$ErrorActionPreference = 'Stop'
$profileName = 'VRIO_AWS_ADMINISTRATOR-092457723885'
$src = 's3://contextweave-jordan-nonprod-092457723885/assistants/jordan/history'
$root = Split-Path -Parent $PSScriptRoot

aws s3 cp "$src/chat.json" "$root\public\data\jordan-chat.json" --profile $profileName
aws s3 cp "$src/gmail.json" "$root\public\data\jordan-gmail.json" --profile $profileName

npm run build --prefix $root
if ($LASTEXITCODE -ne 0) { throw 'build failed' }

aws s3 sync "$root\dist" 's3://contextweave.vriodigital.ai/dist' --delete --profile $profileName
aws cloudfront create-invalidation --distribution-id EJW3IPXHD8GQW --paths '/*' --profile $profileName
