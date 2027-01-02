// SPDX-License-Identifier: GPL-2.0-only
/*
 * ducksvantage_fan.c - Minimal Lenovo WMI full fan speed bridge for DucksVantage.
 *
 * Exposes /sys/bus/platform/drivers/ducksvantage_fan/ducksvantage_fan/fan_fullspeed
 * without registering a conflicting WMI driver, platform_profile handler, EC RAM
 * mapping, hwmon node, LED driver, or hardcoded DMI model table. This keeps
 * mainline lenovo_wmi_gamezone and lenovo_wmi_other fully functional alongside
 * full continuous fan speed control.
 */

#include <linux/acpi.h>
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/sysfs.h>

#define DV_FAN_DRV_NAME "ducksvantage_fan"

#define WMI_GUID_LENOVO_OTHER_METHOD	"DC2A8805-3A8C-41BA-A6F7-092E0089CD3B"
#define WMI_METHOD_GET_FEATURE_VALUE	17
#define WMI_METHOD_SET_FEATURE_VALUE	18
#define DV_FEATURE_FAN_FULLSPEED	0x04020000U

#define WMI_GUID_LENOVO_FAN_METHOD	"92549549-4BDE-4F06-AC04-CE8BF898DBAA"
#define WMI_FAN_GET_FULLSPEED		1
#define WMI_FAN_SET_FULLSPEED		2

enum dv_fan_method {
	DV_METHOD_NONE = 0,
	DV_METHOD_WMI_OTHER,
	DV_METHOD_WMI_FAN,
};

struct dv_wmi_other_set_args {
	u32 feature_id;
	u32 value;
} __packed;

static DEFINE_MUTEX(dv_fan_lock);
static enum dv_fan_method dv_active_method = DV_METHOD_NONE;
static struct platform_device *dv_fan_pdev;

static int dv_wmi_other_read(bool *state)
{
	u32 feature_id = DV_FEATURE_FAN_FULLSPEED;
	struct acpi_buffer in = { sizeof(feature_id), &feature_id };
	struct acpi_buffer out = { ACPI_ALLOCATE_BUFFER, NULL };
	union acpi_object *obj;
	acpi_status status;
	int ret = 0;

	status = wmi_evaluate_method(WMI_GUID_LENOVO_OTHER_METHOD, 0,
				     WMI_METHOD_GET_FEATURE_VALUE, &in, &out);
	if (ACPI_FAILURE(status))
		return -EIO;

	obj = out.pointer;
	if (!obj || obj->type != ACPI_TYPE_INTEGER || obj->integer.value > 1) {
		ret = -EIO;
		goto free_out;
	}

	*state = (obj->integer.value != 0);

free_out:
	kfree(out.pointer);
	return ret;
}

static int dv_wmi_other_write(bool state)
{
	struct dv_wmi_other_set_args payload = {
		.feature_id = DV_FEATURE_FAN_FULLSPEED,
		.value = state ? 1U : 0U,
	};
	struct acpi_buffer in = { sizeof(payload), &payload };
	struct acpi_buffer out = { ACPI_ALLOCATE_BUFFER, NULL };
	acpi_status status;

	status = wmi_evaluate_method(WMI_GUID_LENOVO_OTHER_METHOD, 0,
				     WMI_METHOD_SET_FEATURE_VALUE, &in, &out);
	kfree(out.pointer);
	if (ACPI_FAILURE(status))
		return -EIO;

	return 0;
}

static int dv_wmi_fan_read(bool *state)
{
	struct acpi_buffer in = { 0, NULL };
	struct acpi_buffer out = { ACPI_ALLOCATE_BUFFER, NULL };
	union acpi_object *obj;
	acpi_status status;
	int ret = 0;

	status = wmi_evaluate_method(WMI_GUID_LENOVO_FAN_METHOD, 0,
				     WMI_FAN_GET_FULLSPEED, &in, &out);
	if (ACPI_FAILURE(status))
		return -EIO;

	obj = out.pointer;
	if (!obj) {
		ret = -EIO;
		goto free_out;
	}

	if (obj->type == ACPI_TYPE_INTEGER) {
		if (obj->integer.value > 1) {
			ret = -EIO;
			goto free_out;
		}
		*state = (obj->integer.value != 0);
	} else if (obj->type == ACPI_TYPE_BUFFER &&
		   obj->buffer.length >= 1 &&
		   obj->buffer.pointer &&
		   obj->buffer.pointer[0] <= 1) {
		*state = (obj->buffer.pointer[0] != 0);
	} else {
		ret = -EIO;
	}

free_out:
	kfree(out.pointer);
	return ret;
}

static int dv_wmi_fan_write(bool state)
{
	u8 val = state ? 1 : 0;
	struct acpi_buffer in = { sizeof(val), &val };
	struct acpi_buffer out = { ACPI_ALLOCATE_BUFFER, NULL };
	acpi_status status;

	status = wmi_evaluate_method(WMI_GUID_LENOVO_FAN_METHOD, 0,
				     WMI_FAN_SET_FULLSPEED, &in, &out);
	kfree(out.pointer);
	if (ACPI_FAILURE(status))
		return -EIO;

	return 0;
}

static int dv_fan_read_state(bool *state)
{
	int ret;

	mutex_lock(&dv_fan_lock);
	switch (dv_active_method) {
	case DV_METHOD_WMI_OTHER:
		ret = dv_wmi_other_read(state);
		break;
	case DV_METHOD_WMI_FAN:
		ret = dv_wmi_fan_read(state);
		break;
	default:
		ret = -ENODEV;
		break;
	}
	mutex_unlock(&dv_fan_lock);

	return ret;
}

static int dv_fan_write_state(bool state)
{
	int ret;

	mutex_lock(&dv_fan_lock);
	switch (dv_active_method) {
	case DV_METHOD_WMI_OTHER:
		ret = dv_wmi_other_write(state);
		break;
	case DV_METHOD_WMI_FAN:
		ret = dv_wmi_fan_write(state);
		break;
	default:
		ret = -ENODEV;
		break;
	}
	mutex_unlock(&dv_fan_lock);

	return ret;
}

static ssize_t fan_fullspeed_show(struct device *dev,
				  struct device_attribute *attr, char *buf)
{
	bool state = false;
	int ret;

	ret = dv_fan_read_state(&state);
	if (ret)
		return ret;

	return sysfs_emit(buf, "%d\n", state ? 1 : 0);
}

static ssize_t fan_fullspeed_store(struct device *dev,
				   struct device_attribute *attr,
				   const char *buf, size_t count)
{
	bool state;
	int ret;

	ret = kstrtobool(buf, &state);
	if (ret)
		return ret;

	ret = dv_fan_write_state(state);
	if (ret)
		return ret;

	return count;
}

static DEVICE_ATTR_RW(fan_fullspeed);

static ssize_t method_show(struct device *dev,
			   struct device_attribute *attr, char *buf)
{
	switch (dv_active_method) {
	case DV_METHOD_WMI_OTHER:
		return sysfs_emit(buf, "wmi_other\n");
	case DV_METHOD_WMI_FAN:
		return sysfs_emit(buf, "wmi_fan\n");
	default:
		return sysfs_emit(buf, "none\n");
	}
}

static DEVICE_ATTR_RO(method);

static struct attribute *dv_fan_attrs[] = {
	&dev_attr_fan_fullspeed.attr,
	&dev_attr_method.attr,
	NULL,
};

ATTRIBUTE_GROUPS(dv_fan);

static int dv_fan_probe(struct platform_device *pdev)
{
	return 0;
}

static struct platform_driver dv_fan_driver = {
	.probe = dv_fan_probe,
	.driver = {
		.name = DV_FAN_DRV_NAME,
		.dev_groups = dv_fan_groups,
	},
};

static enum dv_fan_method dv_probe_wmi_method(void)
{
	bool state = false;

	if (wmi_has_guid(WMI_GUID_LENOVO_OTHER_METHOD) &&
	    dv_wmi_other_read(&state) == 0)
		return DV_METHOD_WMI_OTHER;

	if (wmi_has_guid(WMI_GUID_LENOVO_FAN_METHOD) &&
	    dv_wmi_fan_read(&state) == 0)
		return DV_METHOD_WMI_FAN;

	return DV_METHOD_NONE;
}

static int __init dv_fan_init(void)
{
	int ret;

	dv_active_method = dv_probe_wmi_method();
	if (dv_active_method == DV_METHOD_NONE) {
		pr_info(DV_FAN_DRV_NAME ": no compatible Lenovo WMI fan fullspeed method found\n");
		return -ENODEV;
	}

	ret = platform_driver_register(&dv_fan_driver);
	if (ret) {
		dv_active_method = DV_METHOD_NONE;
		return ret;
	}

	dv_fan_pdev = platform_device_register_simple(DV_FAN_DRV_NAME,
						      PLATFORM_DEVID_NONE,
						      NULL, 0);
	if (IS_ERR(dv_fan_pdev)) {
		ret = PTR_ERR(dv_fan_pdev);
		dv_fan_pdev = NULL;
		platform_driver_unregister(&dv_fan_driver);
		dv_active_method = DV_METHOD_NONE;
		return ret;
	}

	pr_info(DV_FAN_DRV_NAME ": loaded (method=%s)\n",
		dv_active_method == DV_METHOD_WMI_OTHER ? "wmi_other" : "wmi_fan");
	return 0;
}

static void __exit dv_fan_exit(void)
{
	if (dv_fan_pdev) {
		platform_device_unregister(dv_fan_pdev);
		dv_fan_pdev = NULL;
	}
	platform_driver_unregister(&dv_fan_driver);
	dv_active_method = DV_METHOD_NONE;
	pr_info(DV_FAN_DRV_NAME ": unloaded\n");
}

module_init(dv_fan_init);
module_exit(dv_fan_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("DucksVantage Contributors");
MODULE_DESCRIPTION("Minimal Lenovo WMI full fan speed bridge for DucksVantage");
MODULE_VERSION("2.7.0");
MODULE_ALIAS("dmi:*:svnLENOVO:*");
