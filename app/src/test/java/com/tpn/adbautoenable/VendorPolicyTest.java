package com.tpn.adbautoenable;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class VendorPolicyTest {

    @Test
    public void detectsCommonAndroidVendors() {
        assertEquals(VendorPolicy.VENDOR_HONOR, VendorPolicy.vendorOf("HONOR", "HONOR"));
        assertEquals(VendorPolicy.VENDOR_HONOR, VendorPolicy.vendorOf("", "hihonor"));
        assertEquals(VendorPolicy.VENDOR_HUAWEI, VendorPolicy.vendorOf("HUAWEI", "HONOR"));
        assertEquals(VendorPolicy.VENDOR_XIAOMI, VendorPolicy.vendorOf("Xiaomi", "Redmi"));
        assertEquals(VendorPolicy.VENDOR_VIVO, VendorPolicy.vendorOf("vivo", "iQOO"));
        assertEquals(VendorPolicy.VENDOR_OPPO, VendorPolicy.vendorOf("OnePlus", "OnePlus"));
        assertEquals(VendorPolicy.VENDOR_SAMSUNG, VendorPolicy.vendorOf("samsung", "samsung"));
        assertEquals(VendorPolicy.VENDOR_GENERIC, VendorPolicy.vendorOf("Google", "Pixel"));
        assertEquals(VendorPolicy.VENDOR_GENERIC, VendorPolicy.vendorOf(null, null));
    }

    @Test
    public void honorPagesIncludeHonorAndHuaweiFallbacks() {
        assertFalse(VendorPolicy.pages(VendorPolicy.VENDOR_HONOR).isEmpty());
        assertEquals("com.hihonor.systemmanager",
                VendorPolicy.pages(VendorPolicy.VENDOR_HONOR).get(0).pkg);
        assertTrue(VendorPolicy.pages(VendorPolicy.VENDOR_SAMSUNG).isEmpty());
    }

    @Test
    public void allVendorsProvideConciseGuidanceAndButtonLabel() {
        String[] vendors = {
                VendorPolicy.VENDOR_HONOR,
                VendorPolicy.VENDOR_HUAWEI,
                VendorPolicy.VENDOR_XIAOMI,
                VendorPolicy.VENDOR_VIVO,
                VendorPolicy.VENDOR_OPPO,
                VendorPolicy.VENDOR_SAMSUNG,
                VendorPolicy.VENDOR_GENERIC
        };
        for (String vendor : vendors) {
            assertFalse(VendorPolicy.guideText(vendor).trim().isEmpty());
            assertFalse(VendorPolicy.buttonLabel(vendor).trim().isEmpty());
            assertFalse(VendorPolicy.vendorDisplayName(vendor).trim().isEmpty());
        }
    }
}
