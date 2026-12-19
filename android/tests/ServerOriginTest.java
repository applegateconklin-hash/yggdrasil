package com.brokkr.watchtower;

public final class ServerOriginTest {
    public static void main(String[] args) {
        ServerOrigin configured = ServerOrigin.parse(" https://WATCHTOWER.test-tailnet.ts.net:8443/world-controls/ ");
        check(configured.value.equals("https://watchtower.test-tailnet.ts.net:8443"));
        check(configured.allows("https://watchtower.test-tailnet.ts.net:8443/api/state"));
        check(ServerOrigin.parse("https://watchtower.test-tailnet.ts.net/watchtower/").value.equals("https://watchtower.test-tailnet.ts.net"));
        ServerOrigin standard = ServerOrigin.parse("https://watchtower.test-tailnet.ts.net:443/");
        check(standard.allows("https://watchtower.test-tailnet.ts.net"));
        check(!configured.allows("https://watchtower.test-tailnet.ts.net/api/state"));
        check(!configured.allows("https://watchtower.test-tailnet.ts.net:8443@invalid.example/"));
        check(!configured.allows("https://watchtower.test-tailnet.ts.net:8443.invalid.example/"));
        check(!configured.allows("https://different.test-tailnet.ts.net:8443/"));
        check(!configured.allows("file:///sdcard/action.csv"));
        check(!configured.allows("https://watchtower.test-tailnet.ts.net:8443@watchtower.test-tailnet.ts.net:8443"));
        for (String input : new String[]{"http://watchtower.test-tailnet.ts.net", "https://127.0.0.1:8443",
                "https://watchtower.test-tailnet.ts.net:", "https://watchtower.test-tailnet.ts.net:65536",
                "https://watchtower.test-tailnet.ts.net:0", "https://user@watchtower.test-tailnet.ts.net",
                "https://test-tailnet.ts.net", "https://watchtower.test-tailnet.ts.net/?token=abc",
                "https://watchtower.test-tailnet.ts.net/#value", "https://watchtower.test-tailnet.ts.net/unknown",
                "https://watchtower.test-tailnet.ts.net.bad.example"}) {
            try { ServerOrigin.parse(input); throw new AssertionError(input); }
            catch (IllegalArgumentException expected) { }
        }
        System.out.println("22 origin and navigation checks passed.");
    }

    private static void check(boolean value) {
        if (!value) throw new AssertionError("Origin check failed.");
    }
}
