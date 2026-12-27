# shellcheck disable=SC2086  # word-splitting normalizes the space-separated list
printf 'repos=[%s] loop_ns=[%s]\n' "$(echo $REPOS)" "$LOOP_NS_ARG"
