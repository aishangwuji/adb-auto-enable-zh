package com.tpn.adbautoenable;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * Pure-Java vendor detection, settings page routing table, and concise keep-alive guidance.
 */
final class VendorPolicy {

    static final String VENDOR_HONOR = "honor";
    static final String VENDOR_HUAWEI = "huawei";
    static final String VENDOR_XIAOMI = "xiaomi";
    static final String VENDOR_VIVO = "vivo";
    static final String VENDOR_OPPO = "oppo";
    static final String VENDOR_SAMSUNG = "samsung";
    static final String VENDOR_GENERIC = "generic";

    static final class Page {
        final String pkg;
        final String cls;

        Page(String pkg, String cls) {
            this.pkg = pkg;
            this.cls = cls;
        }
    }

    private VendorPolicy() {}

    static String vendorOf(String manufacturer, String brand) {
        String matched = match(manufacturer);
        if (matched != null) {
            return matched;
        }
        matched = match(brand);
        return matched != null ? matched : VENDOR_GENERIC;
    }

    private static String match(String raw) {
        if (raw == null) {
            return null;
        }
        String normalized = raw.trim().toLowerCase(Locale.ROOT);
        if (normalized.isEmpty()) {
            return null;
        }
        if (startsWithAny(normalized, "huawei")) {
            return VENDOR_HUAWEI;
        }
        if (startsWithAny(normalized, "honor", "hihonor")) {
            return VENDOR_HONOR;
        }
        if (startsWithAny(normalized, "xiaomi", "redmi", "poco")) {
            return VENDOR_XIAOMI;
        }
        if (startsWithAny(normalized, "vivo", "iqoo")) {
            return VENDOR_VIVO;
        }
        if (startsWithAny(normalized, "oppo", "oneplus", "realme")) {
            return VENDOR_OPPO;
        }
        if (startsWithAny(normalized, "samsung")) {
            return VENDOR_SAMSUNG;
        }
        return null;
    }

    private static boolean startsWithAny(String value, String... prefixes) {
        for (String prefix : prefixes) {
            if (value.startsWith(prefix)) {
                return true;
            }
        }
        return false;
    }

    static List<Page> pages(String vendor) {
        if (VENDOR_HONOR.equals(vendor)) {
            return Arrays.asList(
                    new Page("com.hihonor.systemmanager", "com.hihonor.systemmanager.startupmgr.ui.StartupNormalAppListActivity"),
                    new Page("com.hihonor.systemmanager", "com.hihonor.systemmanager.appcontrol.activity.StartupAppControlActivity"),
                    new Page("com.huawei.systemmanager", "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity")
            );
        }
        if (VENDOR_HUAWEI.equals(vendor)) {
            return Arrays.asList(
                    new Page("com.huawei.systemmanager", "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity"),
                    new Page("com.huawei.systemmanager", "com.huawei.systemmanager.appcontrol.activity.StartupAppControlActivity"),
                    new Page("com.huawei.systemmanager", "com.huawei.systemmanager.optimize.process.ProtectActivity")
            );
        }
        if (VENDOR_XIAOMI.equals(vendor)) {
            return Arrays.asList(
                    new Page("com.miui.powerkeeper", "com.miui.powerkeeper.ui.HiddenAppsConfigActivity"),
                    new Page("com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity")
            );
        }
        if (VENDOR_VIVO.equals(vendor)) {
            return Arrays.asList(
                    new Page("com.vivo.abe", "com.vivo.applicationbehaviorengine.ui.ExcessivePowerManagerActivity"),
                    new Page("com.iqoo.powersaving", "com.iqoo.powersaving.PowerSavingManagerActivity"),
                    new Page("com.vivo.permissionmanager", "com.vivo.permissionmanager.activity.BgStartUpManagerActivity")
            );
        }
        return Collections.emptyList();
    }

    static String vendorDisplayName(String vendor) {
        if (VENDOR_HONOR.equals(vendor)) return "荣耀 MagicOS";
        if (VENDOR_HUAWEI.equals(vendor)) return "华为 HarmonyOS / EMUI";
        if (VENDOR_XIAOMI.equals(vendor)) return "小米 HyperOS / MIUI";
        if (VENDOR_VIVO.equals(vendor)) return "vivo / iQOO";
        if (VENDOR_OPPO.equals(vendor)) return "OPPO / 一加 / 真我";
        if (VENDOR_SAMSUNG.equals(vendor)) return "三星 One UI";
        return "Android 通用";
    }

    static String buttonLabel(String vendor) {
        if (VENDOR_HONOR.equals(vendor) || VENDOR_HUAWEI.equals(vendor)) {
            return "打开应用启动管理";
        }
        if (VENDOR_XIAOMI.equals(vendor)) {
            return "打开省电策略";
        }
        if (VENDOR_VIVO.equals(vendor)) {
            return "打开后台高耗电";
        }
        return "打开应用后台设置";
    }

    static String guideText(String vendor) {
        if (VENDOR_HONOR.equals(vendor) || VENDOR_HUAWEI.equals(vendor)) {
            return "应用启动管理 → 找到本应用 → 关闭「自动管理」→ 打开「允许自启动、允许关联启动、允许后台活动」";
        }
        if (VENDOR_XIAOMI.equals(vendor)) {
            return "省电策略选「无限制」→ 并在自启动管理中允许自启动";
        }
        if (VENDOR_VIVO.equals(vendor)) {
            return "后台高耗电 → 开启「允许后台高耗电」及自启动";
        }
        if (VENDOR_OPPO.equals(vendor)) {
            return "耗电管理 → 开启「允许完全后台行为」与「允许自启动」";
        }
        if (VENDOR_SAMSUNG.equals(vendor)) {
            return "电池 → 选择「不受限制」";
        }
        return "应用信息 → 电池 → 选择「不受限制」";
    }
}
