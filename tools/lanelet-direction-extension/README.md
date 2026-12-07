# Lanelet Direction Viewer

在 TIER IV Vector Map Builder 页面叠加 Lanelet 行驶方向箭头和车道 ID。

## 安装

1. Chrome 打开 `chrome://extensions`，Edge 打开 `edge://extensions`。
2. 开启“开发者模式”，点击“加载已解压的扩展程序”。
3. 选择本文件所在目录 `D:\slam\slam_lig\tools\lanelet-direction-extension`。
4. 刷新 `https://tools.tier4.jp/vector_map_builder_ll2/`。
5. 加载地图，勾选页面右下角的“显示 Lanelet 行驶方向”。

青色箭头表示单向车道。`one_way=no` 的车道显示黄色双向箭头。数字是 Lanelet ID。
箭头取自编辑器根据左右边界和反向标记计算的车道中心路径，无显式中心线的车道也可以显示。
修改地图或 Reverse Direction 后，插件约每 700 毫秒更新地图数据。视角变化按动画帧更新投影。

## 排查

- 如果没有看到开关，确认扩展已启用，并刷新编辑器标签页。
- “等待加载 Lanelet 地图”表示尚未读取到编辑器中的地图数据。
- “等待编辑器视角数据”时，尝试缩放或旋转地图。
- 网站升级可能改变内部地图或渲染接口，此时需要适配插件。

该扩展只绘制叠加图层，不保存或修改地图，不发出网络请求。
仅在上述 Vector Map Builder 地址运行，未申请浏览记录或跨站访问权限。

## 验证范围

浏览器测试页已验证 React 地图发现、WebGL 矩阵读取、箭头绘制、数据更新和显示开关。
实际已登录编辑器的地图叠加效果仍需核对，尤其是网站新增的坐标变换和多地图场景。

## 更新 0.1.1

兼容只上传 projectionMatrix 和 modelViewMatrix 的 WebGL2 着色器，并优先使用可读取到的编辑器相机。已验证该矩阵组合下箭头显示及方向反转。

更新扩展时，先保存编辑中的地图，再在扩展管理页点击本扩展的重新加载按钮，最后刷新编辑器页面。
