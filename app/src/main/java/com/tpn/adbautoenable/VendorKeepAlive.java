package com.tpn.adbautoenable;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.PowerManager;
import android.provider.Settings;

/**
 * Android adapter for battery optimization exemption checks and vendor keep-alive navigation.
 */
final class VendorKeepAlive {

    private VendorKeepAlive() {}

    static String currentVendor() {
        return VendorPolicy.vendorOf(Build.MANUFACTURER, Build.BRAND);
    }

    static boolean isIgnoringBatteryOptimizations(Context context) {
        PowerManager pm = context.getSystemService(PowerManager.class);
        return pm != null && pm.isIgnoringBatteryOptimizations(context.getPackageName());
    }

    static String openBatteryOptimization(Context context) {
        Uri packageUri = Uri.parse("package:" + context.getPackageName());
        Intent[] candidates = new Intent[]{
                new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, packageUri),
                new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS),
                new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, packageUri)
        };
        for (int i = 0; i < candidates.length; i++) {
            if (tryStartActivity(context, candidates[i])) {
                return i == 0 ? "battery" : "details";
            }
        }
        return null;
    }

    static String openVendorKeepAliveSettings(Context context) {
        PackageManager pm = context.getPackageManager();
        String packageName = context.getPackageName();
        String appLabel = context.getApplicationInfo().loadLabel(pm).toString();
        String vendor = currentVendor();

        for (VendorPolicy.Page page : VendorPolicy.pages(vendor)) {
            Intent intent = new Intent().setComponent(new ComponentName(page.pkg, page.cls));
            if (VendorPolicy.VENDOR_XIAOMI.equals(vendor)) {
                intent.putExtra("package_name", packageName);
                intent.putExtra("package_label", appLabel);
            }
            try {
                ActivityInfo info = intent.resolveActivityInfo(pm, 0);
                if (info == null || !info.exported) {
                    continue;
                }
                if (tryStartActivity(context, intent)) {
                    return "vendor";
                }
            } catch (Exception ignored) {
                // Fall through to the next candidate or system app details.
            }
        }

        Uri packageUri = Uri.parse("package:" + packageName);
        Intent details = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, packageUri);
        return tryStartActivity(context, details) ? "details" : null;
    }

    private static boolean tryStartActivity(Context context, Intent intent) {
        try {
            if (!(context instanceof Activity)) {
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            }
            context.startActivity(intent);
            return true;
        } catch (Exception e) {
            return false;
        }
    }
}
