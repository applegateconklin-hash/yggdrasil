package com.brokkr.watchtower;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;
import java.util.regex.Pattern;

final class ServerOrigin {
    private static final String LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?";
    private static final Pattern HOST = Pattern.compile(LABEL + "\\." + LABEL + "\\.ts\\.net");
    final String value;
    private final String host;
    private final int port;

    private ServerOrigin(String host, int port) {
        this.host = host;
        this.port = port;
        value = "https://" + host + (port == 443 ? "" : ":" + port);
    }

    static ServerOrigin parse(String input) {
        try {
            URI url = new URI(input.trim());
            String host = url.getHost();
            String path = url.getRawPath();
            if (!"https".equalsIgnoreCase(url.getScheme()) || host == null ||
                    url.getRawUserInfo() != null || url.getRawQuery() != null || url.getRawFragment() != null ||
                    !(path.isEmpty() || path.equals("/") || path.equals("/world-controls/") || path.equals("/watchtower/")) ||
                    !HOST.matcher(host.toLowerCase(Locale.ROOT)).matches() ||
                    url.getPort() == 0 || url.getPort() > 65535 || url.getRawAuthority().endsWith(":")) {
                throw new IllegalArgumentException();
            }
            return new ServerOrigin(host.toLowerCase(Locale.ROOT), effectivePort(url));
        } catch (URISyntaxException | IllegalArgumentException error) {
            throw new IllegalArgumentException("Enter a full Tailscale HTTPS address ending in .ts.net, with its port if needed.");
        }
    }

    boolean allows(String destination) {
        try {
            URI url = new URI(destination);
            return "https".equalsIgnoreCase(url.getScheme()) && host.equalsIgnoreCase(url.getHost())
                    && effectivePort(url) == port && url.getRawUserInfo() == null;
        } catch (URISyntaxException | NullPointerException error) {
            return false;
        }
    }

    private static int effectivePort(URI url) {
        return url.getPort() == -1 ? 443 : url.getPort();
    }
}
