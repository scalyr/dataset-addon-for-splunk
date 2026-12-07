# -*- coding: utf-8 -*-
import json
import logging
import os.path as op
import time
from logging import Logger
from typing import Optional  # noqa: F401

# adjust paths to make the Splunk app working
import import_declare_test  # noqa: F401
from solnlib import conf_manager, log

APP_NAME = __file__.split(op.sep)[-3]
CONF_NAME = "ta_dataset"

LOGGER = None  # type: Optional[Logger]


# define DataSet API URL for all environments
def get_url(base_url, ds_method):
    if ds_method == "query":
        ds_api_endpoint = "query"
    elif ds_method == "powerquery":
        ds_api_endpoint = "powerQuery"
    elif ds_method == "facet":
        ds_api_endpoint = "facetQuery"
    elif ds_method == "timeseries":
        ds_api_endpoint = "timeseriesQuery"
    elif ds_method == "addevents":
        ds_api_endpoint = "addEvents"

    return base_url + "/api/" + ds_api_endpoint


def logger() -> Logger:
    if LOGGER:
        return LOGGER
    return logging.getLogger()


# returns logger that logs data into file
# /opt/splunk/var/log/splunk/${APP_NAME}/${suffix}
# you should call this function as soon as possible, to set up proper logging
def get_logger(session_key, suffix: str) -> Logger:
    logger = log.Logs().get_logger("{}_{}".format(APP_NAME, suffix))
    log_level = get_log_level(session_key, logging)
    logger.setLevel(log_level)

    global LOGGER
    LOGGER = logger
    return logger


# one conf manager to rule them all
def get_conf_manager(session_key, logger):
    realm = "__REST_CREDENTIAL__#{}#configs/conf-{}_settings".format(
        APP_NAME, CONF_NAME
    )
    try:
        logger.debug("Get conf manager - App: {}; Realm: {}".format(APP_NAME, realm))
        cfm = conf_manager.ConfManager(
            session_key,
            APP_NAME,
            realm=realm,
        )

        return cfm

    except Exception as e:
        msg = (
            "Failed to fetch configuration for realm {}. Check permissions. error={}"
            .format(realm, e)
        )
        logger.error(msg + " - %s", e, exc_info=True)
        raise Exception(msg) from e


def get_log_level(session_key, logger):
    """
    This function returns the log level for the addon from configuration file.
    :param session_key: session key for particular modular input.
    :return : log level configured in addon.
    """
    try:
        cfm = get_conf_manager(session_key, logger)
        logging_details = cfm.get_conf(CONF_NAME + "_settings").get("logging")
        log_level = (
            logging_details.get("loglevel")
            if (logging_details.get("loglevel"))
            else "INFO"
        )
        return log_level

    except Exception as e:
        logger.error(
            "Failed to fetch the log details from the configuration taking INFO as"
            " default level - %s",
            e,
            exc_info=True,
        )
        return "INFO"


def get_proxy(session_key, logger):
    """
    This function returns the proxy settings for the addon from configuration file.
    :param session_key: session key for particular modular input.
    :return : proxy dictionary.
    """
    try:
        cfm = get_conf_manager(session_key, logger)
        try:
            # MM: it does not have key `proxy_enabled, it has key - disabled
            #  {'disabled': '0', 'eai:appName': 'TA_dataset' ...
            proxy_details = cfm.get_conf(CONF_NAME + "_settings").get("proxy")
            proxy_enabled = proxy_details.get("proxy_enabled", 0)
        except Exception as e:
            logger.debug("No proxy information defined: {}".format(e), exc_info=True)
            return None

        if int(proxy_enabled) == 0:
            return None
        else:
            proxy_type = proxy_details.get("proxy_type")
            proxy_host = proxy_details.get("proxy_url")
            proxy_port = proxy_details.get("proxy_port")
            proxy_username = proxy_details.get("proxy_username")
            proxy_password = proxy_details.get("proxy_password")
            proxies = {}
            proxy_url = ""
            if proxy_type:
                proxy_url += proxy_type
            else:
                proxy_url += "http"
            proxy_url += "://"
            if proxy_username:
                proxy_url += proxy_username
            if proxy_password:
                proxy_url += ":" + proxy_password
            if proxy_username:
                proxy_url += "@"
            proxy_url += proxy_host
            proxy_url += ":" + proxy_port

            proxies["http"] = proxy_url
            proxies["https"] = proxies["http"]

            return proxies

    except Exception as e:
        logger.info("Failed to fetch proxy information: {}".format(e), exc_info=True)
        return None


def get_acct_info(self, logger, account=None):
    logger.debug(
        "DataSetFunction={}, startTime={}".format("get_acct_info", time.time())
    )
    acct_dict = {}
    conf_name = "ta_dataset_account"

    if account is not None:
        # wildcard to use all accounts
        if account == "*":
            try:
                confs = self.service.confs[conf_name]
                for conf in confs:
                    acct_dict[conf.name] = {}
                    acct_dict[conf.name]["base_url"] = conf.url
                    acct_dict[conf.name]["ds_api_key"] = get_token_from_config(
                        self, conf, conf.name, logger
                    )
                    acct_dict = update_tenant_conf(conf, conf.name, acct_dict, logger)
            except Exception as e:
                msg = "Error retrieving add-on settings, error = {}".format(e)
                logger.error(msg + " - %s", e, exc_info=True)
                raise Exception(msg) from e
        else:
            try:
                # Split the comma-separated account string into a cleaned list of account names
                entries = [a.strip() for a in account.split(",") if a.strip()]

                try:
                    # Retrieve the configuration group from Splunk based on conf_name
                    confs_obj = self.service.confs[conf_name]
                except KeyError:
                    raise KeyError(f"Config group '{conf_name}' not found")

                # Build a case-insensitive lookup map of account names to their config objects
                conf_by_name_cf = {}

                def _add_conf(name: str, conf):
                    #  Normalize config name for case-insensitive matching and detect collisions
                    k = name.casefold()
                    if k in conf_by_name_cf and conf_by_name_cf[k] is not conf:
                        raise ValueError(
                            f"Ambiguous account name '{name}': multiple configs collide case-insensitively"
                        )
                    conf_by_name_cf[k] = conf

                if isinstance(confs_obj, dict):
                    # Handle confs returned as a dictionary
                    for k, conf in confs_obj.items():
                        _add_conf(k, conf)
                        if getattr(conf, "name", None):
                            _add_conf(conf.name, conf)
                else:
                    # Handle confs returned as an iterable of config objects
                    for conf in confs_obj:
                        if not getattr(conf, "name", None):
                            continue
                        _add_conf(conf.name, conf)

                for entry in entries:
                    # Look up the config using a case-insensitive account name match
                    conf = conf_by_name_cf.get(entry.casefold())
                    if conf is None:
                        raise KeyError(f"Account '{entry}' not found")

                    config_name = conf.name  # canonical stored name
                    acct_dict[config_name] = {}
                    acct_dict[config_name]["base_url"] = conf.url
                    acct_dict[config_name]["ds_api_key"] = get_token_from_config(
                        self, conf, config_name, logger
                    )
                    acct_dict = update_tenant_conf(conf, config_name, acct_dict, logger)
            except Exception as e:
                msg = "Error retrieving account settings, error = {}".format(e)
                logger.error(msg + " - %s", e, exc_info=True)
                raise Exception(msg) from e
    # if account is not defined, try to get the first entry
    # (Splunk sorts alphabetically)
    else:
        try:
            confs = self.service.confs[conf_name]
            for conf in confs:
                acct_dict[conf.name] = {}
                acct_dict[conf.name]["base_url"] = conf.url
                acct_dict[conf.name]["ds_api_key"] = get_token_from_config(
                    self, conf, conf.name, logger
                )
                acct_dict = update_tenant_conf(conf, conf.name, acct_dict, logger)
                break
        except Exception as e:
            msg = (
                "Error retrieving settings. Do you have at least one account in"
                " Configuration?, error = {}".format(e)
            )
            logger.error(msg + " - %s", e, exc_info=True)
            raise Exception(msg) from e
    logger.debug("DataSetFunction={}, endTime={}".format("get_acct_info", time.time()))
    return acct_dict


def update_tenant_conf(conf, conf_name, acct_dict, logger):
    if hasattr(conf, "tenant") and conf.tenant in ["all_scopes", "specified_scopes"]:
        tenant_value = True if conf.tenant == "all_scopes" else False
        acct_dict[conf_name]["tenant"] = tenant_value
        if not tenant_value:
            acct_dict[conf_name]["account_ids"] = get_account_ids(conf, logger)
    return acct_dict


def get_account_ids(conf, logger):
    account_ids_array = []
    if hasattr(conf, "account_ids"):
        account_ids_conf = conf.account_ids
        account_ids_conf = account_ids_conf.strip()
        if account_ids_conf:
            account_ids_array = account_ids_conf.split(",")
        logger.debug(f"the provided account ids in config: {account_ids_array}")
    if not account_ids_array:
        raise Exception(
            "Tenant is false, so please provide the valid comma-separated account IDs"
            " in the account configuration page."
        )
    return account_ids_array


def get_token_from_config(self, conf, name, logger):
    authn_token = ""
    if hasattr(conf, "authn_token_part_one"):
        logger.debug("The AuthN api token first part was available")
        first_half = get_token(self, name, "authn", logger, "authn_token_part_one")
        if not first_half:
            raise Exception(
                "Configuration error: AuthN API Token First Part is not specified"
            )
        authn_token += first_half
    if hasattr(conf, "authn_token_part_two"):
        logger.debug("The AuthN api token second part was available")
        second_part = conf.authn_token_part_two
        if not second_part:
            raise Exception(
                "Configuration error: AuthN API Token Second Part is not specified"
            )
        authn_token += second_part
    if not hasattr(conf, "authn_token_part_one") and not hasattr(
        conf, "authn_token_part_two"
    ):
        logger.debug("The AuthN api token was not available")
        return get_token(self, name, "read", logger)

    return authn_token


def get_tenant_related_payload(ds_acct):
    if ds_acct.get("tenant") is not None:
        tenant_value = ds_acct.get("tenant")
        if tenant_value:
            return {"tenant": True}
        return {
            "tenant": False,
            "accountIds": ds_acct["account_ids"],
        }
    return {}


# Newer splunktaucclib/solnlib versions split a credential bigger than Splunk's
# ~255 character limit into several storage/passwords entries whose usernames
# are "<account>``splunk_cred_sep``<n>". Older versions stored a single entry
# named "<account>".
CRED_CHUNK_SEPARATOR = "``splunk_cred_sep``"
# solnlib ends a chunked credential with a marker entry, "SPLUNK" with the
# separator between every letter. It is not part of the secret.
CRED_END_MARKER = (
    CRED_CHUNK_SEPARATOR + CRED_CHUNK_SEPARATOR.join("SPLUNK") + CRED_CHUNK_SEPARATOR
)


def get_account_credentials(self, account):
    """Return the account's stored credentials as a dict, joining chunks."""
    realm = "__REST_CREDENTIAL__#{}#configs/conf-{}_account".format(APP_NAME, CONF_NAME)
    acct_cf = account.casefold()
    chunks = {}
    for credential in self.service.storage_passwords:
        if credential.realm != realm or not credential.username:
            continue
        name, sep, index = credential.username.partition(CRED_CHUNK_SEPARATOR)
        if name.casefold() != acct_cf:
            continue
        text = credential.content.get("clear_password") or ""
        if text == CRED_END_MARKER:
            continue
        chunks[int(index) if sep and index.isdigit() else 0] = text
    if not chunks:
        return None
    return json.loads("".join(chunks[i] for i in sorted(chunks)))


def get_token(self, account, token_type, logger, config_key=None):
    try:
        cred_json = get_account_credentials(self, account)
        if cred_json is None:
            logger.debug("the credentials were not retireived")
            return None
        if token_type == "authn":
            return cred_json.get(config_key)
        if token_type == "read":
            return cred_json.get("dataset_log_read_access_key")
        if token_type == "write":
            return cred_json.get("dataset_log_write_access_key")
    except Exception as e:
        logger.error(
            self,
            "Unable to retrieve API token, check configuration. error={} - %s".format(
                e
            ),
            e,
            exc_info=True,
        )


def normalize_time(ds_time):
    """
    This function converts nanoseconds (used by DataSet API) to seconds (used by Splunk)
    :param ds_time: timestamps nanoseconds
    :return : timestamp in seconds
    """
    splunk_dt = ds_time / 1000000000
    return splunk_dt


def relative_to_epoch(relative):
    """
    This function returns epoch time from a relative time
    :param relative: shorthand relative time stamp (e.g. "24h" for 24 hours ago)
    :return : time_relative in epoch as an integer
    """
    relative_num = int(relative[0:-1])
    relative_unit = relative[-1:]
    # get current epoch time in milliseconds
    time_current = int(time.time())
    num_seconds = 1
    if relative_unit == "m":
        num_seconds = num_seconds * 60
    elif relative_unit == "h":
        num_seconds = num_seconds * 60 * 60
    elif relative_unit == "d":
        num_seconds = num_seconds * 60 * 60 * 24

    time_relative = time_current - (relative_num * num_seconds)
    return time_relative
