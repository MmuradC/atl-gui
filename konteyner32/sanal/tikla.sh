#!/bin/sh
# kullanim: tikla.sh X Y
f=/tmp/fare.fifo
echo "m $1 $2" > $f; sleep 0.3; echo d > $f; sleep 0.2; echo u > $f
