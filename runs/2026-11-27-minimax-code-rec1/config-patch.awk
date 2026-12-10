# Mouseion's patch of MiniMax Code's harbor-config.yaml (after Harbor 0.27.0's configure step), run with
#   awk -v model=<model id> -f config-patch.awk harbor-config.yaml > harbor-config.yaml.tmp
# 1. The user's decision (decision 11, high effort through the harness's own model settings): the model entry gets
#    thinking.effortOptions [low, medium, high] and defaultEffort high (mcode then sends reasoning_effort "high"; as
#    Harbor ships it, the entry lists no levels and pi-ai's default "medium" goes out).
# 2. Telemetry off where a setting exists (decision 11): dataContribution.enabled false.
# Exits 1 (no output trusted) when the layout differs from the one `mcode provider add` 0.7.10 writes.
$0 == "      " model ":" && !p {
    print
    print "        thinking:"
    print "          effortOptions: [low, medium, high]"
    print "          defaultEffort: high"
    p = 1
    prev = $0
    next
}
prev == "dataContribution:" && $0 == "  enabled: true" && !d {
    print "  enabled: false"
    d = 1
    prev = $0
    next
}
{ print; prev = $0 }
END { if (!p || !d) exit 1 }
