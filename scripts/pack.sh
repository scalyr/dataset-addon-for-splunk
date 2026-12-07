#!/usr/bin/env bash

SHORT=i:,v:,o:,r:,h
LONG=input:,version:,output:,release:,help
OPTS=$(getopt -a -n pack --options $SHORT --longoptions $LONG -- "$@")

eval set -- "$OPTS"

while :
do
  case "$1" in
    -i | --input )
      input="$2"
      shift 2
      ;;
    -v | --version )
      version="$2"
      shift 2
      ;;
    -o | --output )
      output="$2"
      shift 2
      ;;
    -r | --release )
      release="$2"
      shift 2
      ;;
    -h | --help)
      "This is a pack script"
      exit 2
      ;;
    --)
      shift;
      break
      ;;
    *)
      echo "Unexpected option: $1"
      ;;
  esac
done

echo "Input: ${input}";
echo "Version: ${version}";
echo "Output: ${output}";
echo "Release: ${release}";
echo;

if [ ! -d "${input}" ]; then
  echo "Input directory - ${input} - does not exist.";
  exit 1;
fi;

if [ -z "${version}" ]; then
  echo "Version has to be specified.";
  exit 1;
fi;

echo "Validate package - ${input}" && \
slim validate "${input}" && \
splunk-appinspect inspect "${input}" --included-tags splunk_appinspect && \
echo "Generate package - ${version}" && \
ucc-gen build --source "${input}" --ta-version "${version}" --pip-version 23.2.1 && \
echo "Declaring python.required in generated restmap.conf" && \
sed -i.bak -E 's/^(python\.version[[:space:]]*=[[:space:]]*python3)[[:space:]]*$/\1\npython.required = 3.13/' "${output}/${input}/default/restmap.conf" && rm -f "${output}/${input}/default/restmap.conf.bak" && \
echo "Removing platform-specific binaries (charset_normalizer falls back to pure python)" && \
find "${output}/${input}/lib" -name "*.so" -delete && \
jq '.' globalConfig.json > globalConfig.new.json && \
mv globalConfig.new.json globalConfig.json && \
echo "Updating typing_extensions.py, socks.py and sockshandler.py in lib of output"
cp -f "lib_files/cus_typing_extensions.py" "$output/TA_dataset/lib/typing_extensions.py" && \
cp -f "lib_files/socks.py" "$output/TA_dataset/lib/socks.py" && \
cp -f "lib_files/sockshandler.py" "$output/TA_dataset/lib/sockshandler.py" && \
echo "Construct tarball" && \
slim package "${output}/${input}" -o "${release}" && \
echo "Validate released tarball" && \
slim validate "${release}/${input}-${version}.tar.gz"
