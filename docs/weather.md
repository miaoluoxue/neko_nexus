# 聊天中的天气查询

主人问“明天上海要带伞吗”，由宿主调用 `query_weather(city="上海", day="tomorrow")`。插件只回传当地日期、温度区间、天气现象和日内最高降水概率，让猫娘结合对话回答，不另发一条播报。概率不是全天降水时长。未提供城市先询问，不读取定位、IP 或聊天记录。

## 启用

在 `data/config/nexus/settings.json` 的 `sources` 中加入 `openmeteo_daily`，保持 `enabled` 为 true。可复制同目录示例后修改。只开天气时使用 `{"enabled":true,"sources":["openmeteo_daily"]}`。`disabled_providers` 中的 `openmeteo` 可禁用该平台。默认不开启。插件不保存查询位置。

调用时仅将城市名传给 Open-Meteo 地名服务，将候选城市坐标传给预报服务。重名时按省州或国家进一步筛选，不能唯一确认则由猫娘向主人询问。使用 [Open-Meteo](https://open-meteo.com/) 的公共非商业 API，地名数据来源 GeoNames；对外发布时保留来源并核对服务条款。

## 验收

验证开关关闭零请求、输入不合法不请求、同名不猜测、预报前重新核对开关、今日与明日字段不串位、缺失值不当成零、异常不泄露响应正文、工具只交回摘要。离线模拟不代替实际天气服务与宿主联调。
