# Config Help

- `config_file` - Path to your gallery-dl config file. (include the file extension)
- `log_file` - Path to your gallery-dl logs file.
- `dl_folder` - Path to a folder to store your downloaded media. Changing this will not reset the download state of a subscription.
- `setup` - Checks if you've used batchGDL before. This prompts new users to edit the config file on the first launch.
- `oauth-sites` - An array of sites that require OAuth to download (protected) media.
- `download-jobs`
  - `single` - A list of your "single" tab download jobs and their config.
  - `subscription` - A list of your subscription tab download jobs and their config.
- `global-flags-single` - Extra flags applied to every download job in the singles tab.
- `global-flags-subscriptions` - Extra flags applied to every download job in the subscription tab.
- `config_ver` - The version of the config file format. (Don't modify this.)

Download lists are formatted like so:
```
{
  "download-jobs": {
    "single":{
      "list_one_name":[
          "list_file", 
          "dest_folder", 
          "extra_flags"
          ],
      }
    "subscription": {
      "subscription_one_name":
        ["dest_folder", 
        "list_file", 
        "archive", 
        "extra_flags"],
      }
  }
}
```

- `list_file` - Filename of the job's list file. (no extension)
- `dest_folder` - The job's download subfolder. (located underneath `dl_folder`)
  - If you want to group certain download jobs together (e.g. Fantasy Art) then you could give every download job in this "category" the same destination folder.
- `archive` - Filename of the job's archive file. (no extension)
- `extra_flags` - Additional flags to use for this specific download job.
> Note:
> 
> Flags in `extra_flags` are passed into the download command after the global flags. If the duplicated flag takes only one value, the one specified in this field will override the one listed in the global flags. If the flag takes multiple values or can be repeated, both values will be applied. Check the gallery-dl documentation to make sure your combination won't cause unintended behavior.

# Template (v2)
```
{
  "config_file": "gdl-config.json",
  "log_file": "logfile_latest.txt",
  "dl_folder": "downloads/",
  "setup": "false",
  "oauth-sites": [
    ""
  ],
  "download-jobs": {
    "single": {},
    "subscription": {}
  },
  "global-flags-single": [
    "--cookies-from-browser firefox"
  ],
  "global-flags-subscriptions": [
    "--filter 'date >= datetime(1970, 1, 1) or abort()' --cookies-from-browser firefox"
  ],
  "config_ver": 2
}
```
> Note that the format of the date filter is `datetime(YYYY, MM, DD)`.