"""Station groups that belong to a site: 一区 and 二区 can each have their own 2栋.

config.json ("groups") has the groups for 所有站点, station.json ("site_groups": {site: {group:
stations}}) those of one site. 0.3.19 had every group in config.json and its site in station.json
("group_sites": {group: site}); that is read as it is, and written the new way when a group is saved.

Whoever reads stations or groups that belong to a site asks for_site(): the name 2栋 means
another thing at another site. use_own_folder() makes tidypptsdd's downloads do that too.
"""

from __future__ import annotations


def split(config, s: dict | None = None) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """(the groups for all sites, {site: its own groups}). Those of a deleted site are for all."""
    from . import settings

    s = settings.load() if s is None else s
    shared = dict(config.groups)
    owned = {site: dict(groups) for site, groups in (s.get("site_groups") or {}).items()}
    sites = [p.name for p in config.profiles]
    for name, site in (s.get("group_sites") or {}).items():
        if site in sites and name in shared:
            owned.setdefault(site, {}).setdefault(name, shared[name])
            del shared[name]
    for site in [site for site in owned if site not in sites]:
        left = {name: spec for name, spec in owned.pop(site).items() if shared.setdefault(name, spec) != spec}
        if left:        # another group has the name now: kept for when the site is made again
            owned[site] = left
    return shared, owned


def _over(low: dict[str, str], high: dict[str, str]) -> dict[str, str]:
    """Both; of the same name (Batch1 = batch1) the one of `high`."""
    names = {name.casefold() for name in high}
    return {**{name: spec for name, spec in low.items() if name.casefold() not in names}, **high}


def for_site(site: str, config, s: dict | None = None) -> dict[str, str]:
    """The groups as a site means them: its own, else those for all sites, else those of the one
    other site that has the name (a daily task may use them since before they had a site).
    A name of several other sites means nothing here: nobody knows which."""
    from tidypptsdd.downloader import parse_locations

    shared, owned = split(config, s)
    others: dict[str, list[tuple[str, str]]] = {}
    for other, groups in owned.items():
        for name in groups if other != site else ():
            others.setdefault(name.casefold(), []).append((other, name))
    far = {}
    for (other, name), *more in others.values():
        if not more:
            try:        # as numbers: the groups named in it are those of the other site
                far[name] = " ".join(parse_locations(name, _over(shared, owned[other])))
            except ValueError:
                pass
    return _over(_over(far, shared), owned.get(site, {}))


def offered(site: str, config, s: dict | None = None) -> list[str]:
    """The names to choose from for a site: its own and those for all sites."""
    shared, owned = split(config, s)
    return sorted(_over(shared, owned.get(site, {})), key=str.casefold)


def stations(text: str, sites: list[str], config, s: dict | None = None) -> list[str]:
    """The stations of a text that is for several sites: those of each. ValueError when no site knows it."""
    from tidypptsdd.downloader import parse_locations

    found, problem = {}, None
    for site in sites or [""]:
        try:
            found.update(dict.fromkeys(parse_locations(text, for_site(site, config, s))))
        except ValueError as error:
            problem = problem or error
    if problem and not found:
        raise problem
    return list(found)


def unreadable(config, s: dict | None = None) -> set[str]:
    """The daily tasks with a group that is not known."""
    from tidypptsdd.downloader import parse_locations

    from . import batches

    bad = set()
    for task in config.schedules:
        for _, site, locations in batches.rows_of(task):
            try:
                parse_locations(locations, for_site(site, config, s))
            except ValueError:
                bad.add(task.get("name", ""))
    return bad


def by_site(plain_job):
    """tidypptsdd's Config.job(), the download of config.active_profile, with the groups of that site."""

    def job(config, *args, **kwargs):
        made = plain_job(config, *args, **kwargs)
        made.groups = for_site(config.active_profile, config)
        return made

    job.by_site = True
    return job


class SiteConfig:
    """The settings for a window of tidypptsdd that reads config.groups: those of the site chosen there."""

    def __init__(self, config, site):
        self.__dict__.update(_config=config, _site=site)

    @property
    def groups(self) -> dict[str, str]:
        return for_site(self._site(), self._config)

    def __getattr__(self, name):
        return getattr(self._config, name)

    def __setattr__(self, name, value):
        setattr(self._config, name, value)
