#!/bin/sh
# Attaches gdb to the running game and prints nativeInput / nativeUpdate / nativeResize calls.
pid=$(pgrep -f 'android-translation-layer -w' | head -1)
base=0x$(grep -m1 'libAngryBirdsSpace.so' /proc/$pid/maps | cut -d- -f1)
addr() { printf '0x%x' $((base + $1)); }
cat > /tmp/g.cmd <<EOF
set pagination off
set confirm off
handle SIGSEGV SIGBUS SIGPIPE SIGUSR1 SIG33 SIG34 SIG35 nostop noprint pass
break *$(addr 0xfbeb0)
commands
silent
printf "nativeInput event=%d x=%.1f y=%.1f index=%d\n", *(int*)(\$esp+12), *(float*)(\$esp+16), *(float*)(\$esp+20), *(int*)(\$esp+24)
continue
end
tbreak *$(addr 0xfd700)
commands
silent
printf "nativeUpdate cagrildi\n"
continue
end
break *$(addr 0xf4dd0)
commands
silent
printf "nativeResize %d x %d\n", *(int*)(\$esp+12), *(int*)(\$esp+16)
continue
end
echo HAZIR\n
continue
EOF
echo "pid=$pid base=$base"
exec gdb -q -batch -x /tmp/g.cmd -p $pid > /ekran/gdb.log 2>&1
