#!/bin/zsh
set -eu
cd "${0:A:h}"
exec ./OpenCompany.app/Contents/MacOS/OpenCompany --browser
