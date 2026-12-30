"""tidyppt-station: one window for the pig performance test stations.

系统关注 and 数据下载 come from tidypptsdd, 数据监控 from tidypptsdm; downloaded
data is monitored right after the download.
"""

from . import later
from ._version import __version__

later.install()

__all__ = ["__version__"]
