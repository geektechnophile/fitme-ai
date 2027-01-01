package ai.fitme.client;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/**
 * FitMe thin-client shell: one system WebView pointed at the local server.
 * The server root redirects to the unified SPA (/avatar/ — FitMe Core,
 * Studio and the Edna Dock/Watch in one build), so this wrapper stays a
 * thin shell over the same frontend; a PWA/Capacitor wrapper around the
 * production build is the planned successor, not a separate codebase.
 *
 * Zero ML/3D compute happens here — every mesh, frame and measurement is produced by
 * the server on the PC. This activity only loads the page, keeps navigation inside the
 * app and hands taps to the JavaScript. The server URL is baked in at build time from
 * gradle.properties (fitme.server).
 */
public class MainActivity extends Activity {

    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);              // the client keeps small state
        settings.setMediaPlaybackRequiresUserGesture(false); // Output 3 plays inline
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return false; // every link stays inside the app
            }
        });

        web.loadUrl(getString(R.string.server_url));
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (web.canGoBack()) {
            web.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
