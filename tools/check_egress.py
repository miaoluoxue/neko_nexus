import sys
from pathlib import Path
from types import ModuleType

package = ModuleType('nexus_local')
package.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules['nexus_local'] = package
from nexus_local.adapters.public_api import verify_exit
from nexus_local.core import traffic
from nexus_local.sandbox import channel


if __name__ == '__main__':
    if traffic.revision() == 'offline':
        raise SystemExit('未配置有效出口策略；没有发送请求。')
    try:
        channel.session()
    except ConnectionError:
        raise SystemExit('控制器未就绪；没有发送请求。')
    try:
        verify_exit()
    except Exception:
        raise SystemExit('核验未通过。请检查隧道、证书、回显格式和预期地址。')
    print('本次回显地址与预期一致。未向业务接口发送数据。')
