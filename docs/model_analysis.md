# F5：扩展特征与模型误差实证分析

基线22特征，扩展26特征；新增rain_flag、此前3小时温度均值/降水和、假期块开始前1/2天标记。
节假日口径沿用项目ETL日历（劳动节、端午节），不是节后标记。
训练截止<2021-06-17，验证06-17~06-23，测试06-24~06-30。训练732万行，验证/测试各84万行。
候选参数与基线相同，各模型用验证RMSE选择；原基线和线上结果不覆盖。
输入天气为历史实测，需求lag为此前已观测真值，评估是滚动一步历史回测。

- lr/rentals: 测试RMSE 6.7204 → 6.7496；验证RMSE 7.5204 → 7.4886。
- rf/rentals: 测试RMSE 7.3551 → 7.3582；验证RMSE 7.8506 → 7.8410。
- gbt/rentals: 测试RMSE 7.1532 → 7.1521；验证RMSE 7.5108 → 7.5844。
- lr/returns: 测试RMSE 6.4586 → 6.4692；验证RMSE 7.4481 → 7.4167。
- rf/returns: 测试RMSE 7.3004 → 7.2833；验证RMSE 8.0297 → 7.9927。
- gbt/returns: 测试RMSE 7.2406 → 7.1670；验证RMSE 7.9159 → 7.8318。

## 特征与分组证据

LR重要性为标准化输入的系数绝对值，按全部特征归一化后取Top15；RF/GBT使用原生重要性。
每个目标独立展示，不能把不同目标的重要性混合。相关特征之间会分摊权重，重要性不等同因果效应。
流量分位只由训练期站点平均租还总量排序确定，相同流量按站点ID稳定打破平局，四组各1250站。
- gbt/rentals Top5: rentals_lag_24h=0.361、rentals_lag_168h=0.133、hour_sin=0.122、rentals_lag_1h=0.065、returns_ma_24h=0.059
- gbt/returns Top5: returns_lag_24h=0.354、returns_lag_168h=0.126、hour_sin=0.089、returns_lag_1h=0.056、is_weekend=0.051
- lr/rentals Top5: rentals_lag_24h=0.195、rentals_lag_168h=0.176、station_mean_returns=0.102、returns_ma_24h=0.100、station_mean_rentals=0.084
- lr/returns Top5: returns_lag_24h=0.299、returns_lag_168h=0.283、returns_lag_1h=0.113、returns_ma_24h=0.037、temp_3h_mean=0.036
- rf/rentals Top5: rentals_lag_24h=0.363、rentals_lag_168h=0.263、rentals_lag_1h=0.110、returns_lag_24h=0.072、hour_sin=0.037
- rf/returns Top5: returns_lag_24h=0.398、returns_lag_168h=0.229、returns_lag_1h=0.106、hour_sin=0.041、returns_ma_3h=0.032

## 高峰与流量分位的直接比较

- rentals高峰（7~9、17~19时）按样本加权MAE：gbt=6.2026, lr=6.1634, rf=6.2898；本次最低为lr。
- rentals Q1：lr MAE=2.0749, rf MAE=2.0817, gbt MAE=2.0001
- rentals Q4：lr MAE=5.9127, rf MAE=5.9708, gbt MAE=5.9083
- returns高峰（7~9、17~19时）按样本加权MAE：gbt=5.8489, lr=5.5811, rf=5.9292；本次最低为lr。
- returns Q1：lr MAE=1.9872, rf MAE=2.0269, gbt MAE=1.9528
- returns Q4：lr MAE=5.3318, rf MAE=5.6102, gbt MAE=5.5254

以上是测试集分组描述；高流量组绝对MAE较大不能直接归因于过拟合，还需要结合规模和学习曲线。

### rentals / flow_quantile
- Q1: lr MAE=2.075 (n=210000), rf MAE=2.082 (n=210000), gbt MAE=2.000 (n=210000)
- Q2: lr MAE=2.505 (n=210000), rf MAE=2.487 (n=210000), gbt MAE=2.431 (n=210000)
- Q3: lr MAE=3.410 (n=210000), rf MAE=3.338 (n=210000), gbt MAE=3.309 (n=210000)
- Q4: lr MAE=5.913 (n=210000), rf MAE=5.971 (n=210000), gbt MAE=5.908 (n=210000)

### rentals / hour
- 0: lr MAE=1.420 (n=35000), rf MAE=1.434 (n=35000), gbt MAE=1.396 (n=35000)
- 1: lr MAE=1.009 (n=35000), rf MAE=1.026 (n=35000), gbt MAE=0.942 (n=35000)
- 10: lr MAE=3.413 (n=35000), rf MAE=3.541 (n=35000), gbt MAE=3.255 (n=35000)
- 11: lr MAE=3.496 (n=35000), rf MAE=3.406 (n=35000), gbt MAE=3.185 (n=35000)
- 12: lr MAE=3.273 (n=35000), rf MAE=3.393 (n=35000), gbt MAE=3.201 (n=35000)
- 13: lr MAE=3.520 (n=35000), rf MAE=3.509 (n=35000), gbt MAE=3.395 (n=35000)
- 14: lr MAE=3.398 (n=35000), rf MAE=3.341 (n=35000), gbt MAE=3.247 (n=35000)
- 15: lr MAE=3.204 (n=35000), rf MAE=3.117 (n=35000), gbt MAE=3.066 (n=35000)
- 16: lr MAE=3.475 (n=35000), rf MAE=3.259 (n=35000), gbt MAE=3.285 (n=35000)
- 17: lr MAE=4.650 (n=35000), rf MAE=4.500 (n=35000), gbt MAE=4.515 (n=35000)
- 18: lr MAE=7.204 (n=35000), rf MAE=7.469 (n=35000), gbt MAE=7.141 (n=35000)
- 19: lr MAE=5.149 (n=35000), rf MAE=5.539 (n=35000), gbt MAE=5.550 (n=35000)
- 2: lr MAE=0.843 (n=35000), rf MAE=0.806 (n=35000), gbt MAE=0.715 (n=35000)
- 20: lr MAE=4.391 (n=35000), rf MAE=4.492 (n=35000), gbt MAE=4.603 (n=35000)
- 21: lr MAE=4.144 (n=35000), rf MAE=3.942 (n=35000), gbt MAE=4.085 (n=35000)
- 22: lr MAE=3.273 (n=35000), rf MAE=3.257 (n=35000), gbt MAE=3.296 (n=35000)
- 23: lr MAE=2.148 (n=35000), rf MAE=2.148 (n=35000), gbt MAE=2.108 (n=35000)
- 3: lr MAE=0.904 (n=35000), rf MAE=0.624 (n=35000), gbt MAE=0.555 (n=35000)
- 4: lr MAE=0.932 (n=35000), rf MAE=0.556 (n=35000), gbt MAE=0.560 (n=35000)
- 5: lr MAE=1.141 (n=35000), rf MAE=0.991 (n=35000), gbt MAE=1.090 (n=35000)
- 6: lr MAE=2.454 (n=35000), rf MAE=2.683 (n=35000), gbt MAE=2.686 (n=35000)
- 7: lr MAE=6.660 (n=35000), rf MAE=6.846 (n=35000), gbt MAE=6.880 (n=35000)
- 8: lr MAE=8.520 (n=35000), rf MAE=8.668 (n=35000), gbt MAE=8.484 (n=35000)
- 9: lr MAE=4.797 (n=35000), rf MAE=4.717 (n=35000), gbt MAE=4.645 (n=35000)

### rentals / weekend
- 周末: lr MAE=3.063 (n=240000), rf MAE=3.013 (n=240000), gbt MAE=3.059 (n=240000)
- 工作日: lr MAE=3.641 (n=600000), rf MAE=3.652 (n=600000), gbt MAE=3.553 (n=600000)

### returns / flow_quantile
- Q1: lr MAE=1.987 (n=210000), rf MAE=2.027 (n=210000), gbt MAE=1.953 (n=210000)
- Q2: lr MAE=2.399 (n=210000), rf MAE=2.425 (n=210000), gbt MAE=2.382 (n=210000)
- Q3: lr MAE=3.139 (n=210000), rf MAE=3.143 (n=210000), gbt MAE=3.120 (n=210000)
- Q4: lr MAE=5.332 (n=210000), rf MAE=5.610 (n=210000), gbt MAE=5.525 (n=210000)

### returns / hour
- 0: lr MAE=1.401 (n=35000), rf MAE=1.451 (n=35000), gbt MAE=1.430 (n=35000)
- 1: lr MAE=1.002 (n=35000), rf MAE=1.024 (n=35000), gbt MAE=0.977 (n=35000)
- 10: lr MAE=3.375 (n=35000), rf MAE=3.461 (n=35000), gbt MAE=3.268 (n=35000)
- 11: lr MAE=3.327 (n=35000), rf MAE=3.332 (n=35000), gbt MAE=3.054 (n=35000)
- 12: lr MAE=3.261 (n=35000), rf MAE=3.483 (n=35000), gbt MAE=3.232 (n=35000)
- 13: lr MAE=3.215 (n=35000), rf MAE=3.355 (n=35000), gbt MAE=3.131 (n=35000)
- 14: lr MAE=3.376 (n=35000), rf MAE=3.413 (n=35000), gbt MAE=3.297 (n=35000)
- 15: lr MAE=3.028 (n=35000), rf MAE=3.003 (n=35000), gbt MAE=2.943 (n=35000)
- 16: lr MAE=3.331 (n=35000), rf MAE=3.197 (n=35000), gbt MAE=3.217 (n=35000)
- 17: lr MAE=4.151 (n=35000), rf MAE=4.080 (n=35000), gbt MAE=4.089 (n=35000)
- 18: lr MAE=6.314 (n=35000), rf MAE=6.638 (n=35000), gbt MAE=6.305 (n=35000)
- 19: lr MAE=4.867 (n=35000), rf MAE=5.200 (n=35000), gbt MAE=5.214 (n=35000)
- 2: lr MAE=0.803 (n=35000), rf MAE=0.784 (n=35000), gbt MAE=0.750 (n=35000)
- 20: lr MAE=3.989 (n=35000), rf MAE=4.093 (n=35000), gbt MAE=4.189 (n=35000)
- 21: lr MAE=3.808 (n=35000), rf MAE=3.605 (n=35000), gbt MAE=3.814 (n=35000)
- 22: lr MAE=2.979 (n=35000), rf MAE=2.989 (n=35000), gbt MAE=3.065 (n=35000)
- 23: lr MAE=2.061 (n=35000), rf MAE=2.101 (n=35000), gbt MAE=2.063 (n=35000)
- 3: lr MAE=0.863 (n=35000), rf MAE=0.634 (n=35000), gbt MAE=0.637 (n=35000)
- 4: lr MAE=0.857 (n=35000), rf MAE=0.569 (n=35000), gbt MAE=0.590 (n=35000)
- 5: lr MAE=0.959 (n=35000), rf MAE=0.908 (n=35000), gbt MAE=0.929 (n=35000)
- 6: lr MAE=2.022 (n=35000), rf MAE=2.249 (n=35000), gbt MAE=2.200 (n=35000)
- 7: lr MAE=5.781 (n=35000), rf MAE=6.195 (n=35000), gbt MAE=6.112 (n=35000)
- 8: lr MAE=7.881 (n=35000), rf MAE=8.821 (n=35000), gbt MAE=8.747 (n=35000)
- 9: lr MAE=4.492 (n=35000), rf MAE=4.640 (n=35000), gbt MAE=4.627 (n=35000)

### returns / weekend
- 周末: lr MAE=2.936 (n=240000), rf MAE=2.908 (n=240000), gbt MAE=2.979 (n=240000)
- 工作日: lr MAE=3.326 (n=600000), rf MAE=3.458 (n=600000), gbt MAE=3.351 (n=600000)

## 可支持的解释与限制

这些结果说明的是固定特征、参数预算与数据窗口下的模型差异。分组误差可以定位困难场景，
但仅凭测试MAE较大不能证明树模型过拟合；需训练/验证学习曲线、深度对照和重复试验才能支持该归因。
本次不宣称线性模型已经达到表达上限，也不从重要性推断树模型完全没有学习交互。
模型是否替换基线按预先约定的验证指标决定，测试集用于最终报告，不作为再次调参依据。
SQL只替换model_importance/model_error，不清空既有504万行预测。候选预测与模型独立交付。
