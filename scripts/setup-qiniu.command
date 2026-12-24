#!/bin/zsh
set -eu
cd "${0:A:h}/.."
umask 077
mkdir -p local
target=local/.env.qiniu
if [[ -e $target || -L $target ]]; then
  echo '已存在 local/.env.qiniu，本次没有覆盖。'
  exit 1
fi
echo 'Lung3DShare · 七牛云私有空间（华东-浙江）'
echo '依次粘贴两套 IAM 凭据，输入时不回显，每项按回车确认。仅保存到本机，不发送网络请求。'
read -r 'bucket?七牛云空间名称 > '
if ! [[ $bucket =~ '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$' ]]; then
  echo '空间名称无效。'
  exit 1
fi
for field in QINIU_WRITE_KEY QINIU_WRITE_SECRET QINIU_READ_KEY QINIU_READ_SECRET; do
  case $field in
    QINIU_WRITE_KEY) label='admin  AccessKey';;
    QINIU_WRITE_SECRET) label='admin  SecretKey';;
    QINIU_READ_KEY) label='reader AccessKey';;
    QINIU_READ_SECRET) label='reader SecretKey';;
  esac
  while true; do
    read -rs "value?$label > "
    echo
    if [[ $value =~ '^[A-Za-z0-9_+=/-]{16,255}$' ]]; then break; fi
    echo '格式不符，请只粘贴密钥值，不带引号或空格。'
  done
  typeset "$field=$value"
done
if [[ $QINIU_WRITE_KEY == $QINIU_READ_KEY || $QINIU_WRITE_SECRET == $QINIU_READ_SECRET ]]; then
  echo '两套凭据不能相同，请检查 IAM 用户后重试。'
  exit 1
fi
set -o noclobber
{
  print -r -- 'STORAGE_PROVIDER=qiniu'
  print -r -- "QINIU_BUCKET=$bucket"
  print -r -- 'QINIU_REGION=cn-east-1'
  for field in QINIU_WRITE_KEY QINIU_WRITE_SECRET QINIU_READ_KEY QINIU_READ_SECRET; do
    print -r -- "$field=${(P)field}"
  done
} > "$target"
echo '已保存到 local/.env.qiniu。请妥善保管，不要分享该文件。'
