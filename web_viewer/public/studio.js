const openLocalization = new URLSearchParams(location.search).get('tab') === 'localization';
import {createApp} from 'vue';
import Button from 'ant-design-vue/es/button';
import { RadarChartOutlined, EnvironmentOutlined, DotChartOutlined, AimOutlined, CarOutlined, ApiOutlined, ExportOutlined } from '@ant-design/icons-vue';
createApp({
  data: () => ({page:openLocalization ? 'localization' : 'mapping', localizationOpened:openLocalization, pointcloudOpened:false, atlasOpened:false, selected:'', loaded:'', datasets:[], notice:'', showDirectoryInput:false, folderPath:'', vehicleHost:'192.168.10.5', vehicleMode:'ssh', vehicleUser:'root', vehicleScheme:'https', vehicleUrl:'', sshUrl:'', sshSerial:0, vehicleOpened:false, vehicleProfileLoading:false, spaceLogin:null, networkStatus:'尚未检查', vehicleSessionStatus:'未启动', vehicleSsid:'@SSID-86F8', wifiPassword:'', wifiControlsVisible:false, wifiConnecting:false}),
  mounted() {
    window.addEventListener('message', this.terminalMessage);
    fetch('/api/default-paths').then(r=>r.json()).then(paths=>{if (!this.folderPath) this.folderPath=paths.maps;}).catch(()=>{});
  },
  beforeUnmount() { window.removeEventListener('message', this.terminalMessage); },
  computed: {
    atlasUrl() {
      return this.atlasOpened && this.loaded ? '/atlas/' + encodeURIComponent(this.loaded) + '/index.html?view=satellite' : '';
    },
    pointcloudUrl() {
      return this.pointcloudOpened ? '/pointcloud.html?dataset=' + encodeURIComponent(this.loaded) : '';
    }
  },
  methods: {
    terminalMessage(event) {
      if (event.origin === location.origin && event.source === this.$refs.ssh?.contentWindow
          && event.data?.type === 'vehicle-ssh-status') this.vehicleSessionStatus = event.data.text;
    },
    async openTerminalWindow() {
      if (!this.sshUrl) return;
      const params = new URL(this.sshUrl, location.href).searchParams;
      try {
        const api = window.pywebview?.api;
        if (api?.open_terminal_window) {
          await api.open_terminal_window(params.get('host'), params.get('username'), params.get('auth') === 'profile');
        } else {
          const popup = window.open(this.sshUrl, '_blank', 'popup,width=960,height=600,resizable=yes');
          if (!popup) throw Error('请允许此页面打开弹出窗口');
          popup.opener = null;
        }
      } catch (error) {
        this.vehicleSessionStatus = '新开终端失败：' + error.message;
      }
    },
    async openVehiclePage() {
      this.page = 'vehicle';
      if (this.vehicleOpened) return;
      this.vehicleOpened = true;
      this.vehicleProfileLoading = true;
      try {
        const response = await fetch('/api/vehicle/default-profile', {method:'POST'});
        const profile = await response.json();
        if (!response.ok) throw Error(profile.detail || '默认配置读取失败');
        this.applyVehicleProfile(profile, true);
        if (this.page === 'vehicle') await this.startVehicleSession();
        else this.vehicleOpened = false;
      } catch (error) { this.vehicleSessionStatus = error.message; }
      finally { this.vehicleProfileLoading = false; }
    },
    applyVehicleProfile(profile, isDefault) {
        const {host, username, ssid, wifiPassword = '', mode = 'ssh', scheme = 'https'} = profile;
        if (typeof host !== 'string' || !/^(?:0|[1-9]\d{0,2})(?:\.(?:0|[1-9]\d{0,2})){3}$/.test(host)
            || host.split('.').some(part => Number(part) > 255)) throw Error('host 需要填写 IPv4 地址');
        if (typeof username !== 'string' || !/^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}$/.test(username)) throw Error('username 无效');
        if (typeof ssid !== 'string' || !ssid || new TextEncoder().encode(ssid).length > 32
            || typeof wifiPassword !== 'string') throw Error('请检查 ssid 和 wifiPassword');
        if (!['ssh', 'web'].includes(mode) || !['https', 'http'].includes(scheme)) throw Error('mode 或 scheme 无效');
        Object.assign(this, {vehicleHost:host, vehicleUser:username, vehicleSsid:ssid, wifiPassword,
          spaceLogin:profile.sshPassword === ' ' || (isDefault && profile.useSpacePassword) ? {host, username} : null,
          vehicleMode:mode, vehicleScheme:scheme, vehicleUrl:'', sshUrl:'', networkStatus:'尚未检查',
          wifiControlsVisible:!isDefault, notice:''});
    },
    async importVehicleProfile(event) {
      const input = event.target;
      const file = input.files[0];
      if (!file) return;
      try {
        if (file.size > 65536) throw Error('配置文件超过 64 KB');
        const profile = JSON.parse(await file.text());
        this.applyVehicleProfile(profile, false);
        this.vehicleSessionStatus = '已导入 ' + file.name;
      } catch (error) { this.vehicleSessionStatus = '导入失败：' + error.message; }
      finally { input.value = ''; }
    },
    // 在统一工作区中创建 SSH 或 Web 实车会话。
    async startVehicleSession() {
      const action = this.vehicleMode;
      const params = new URLSearchParams();
      params.set('host', this.vehicleHost);
      if (action === 'ssh') {
        params.set('username', this.vehicleUser);
        if (this.spaceLogin?.host === this.vehicleHost && this.spaceLogin.username === this.vehicleUser) {
          params.set('auth', 'profile');
        }
        this.vehicleUrl = '';
        this.vehicleSessionStatus = '正在启动 SSH';
        this.sshUrl = '/vehicle-ssh.html?' + params + '&session=' + (++this.sshSerial);
        return;
      }
      params.set('scheme', this.vehicleScheme);
      try {
        const response = await fetch('/api/vehicle/web?' + params, {method:'POST'});
        if (!response.ok) throw Error((await response.json()).detail || '打开失败');
        this.sshUrl = '';
        this.vehicleUrl = (await response.json()).url;
        this.vehicleSessionStatus = '正在打开域控登录页 · ' + this.vehicleUrl;
      } catch (error) { this.vehicleSessionStatus = error.message; }
    },
    // 通过 Windows WLAN 服务加入车辆网络，密码只随本次请求提交。
    async connectVehicleWifi() {
      this.wifiConnecting = true;
      this.networkStatus = '正在连接 ' + this.vehicleSsid + '…';
      try {
        const response = await fetch('/api/vehicle/wifi', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ssid:this.vehicleSsid,password:this.wifiPassword})});
        const result = await response.json().catch(() => null);
        if (!response.ok || result?.connected !== true) {
          throw Error(result?.detail || ('局域网服务未能确认连接（HTTP ' + response.status + '）'));
        }
        this.networkStatus = '已连接车辆 Wi-Fi ' + this.vehicleSsid;
        this.wifiPassword = '';
      } catch (error) { this.networkStatus = error.message; }
      finally { this.wifiConnecting = false; }
    },
    async openVectorEditor(event) {
      const api = window.pywebview?.api;
      if (typeof api?.open_vector_editor !== 'function') return;
      event.preventDefault();
      try {
        if (!await api.open_vector_editor()) throw Error('系统浏览器未能打开地图编辑器');
      } catch (error) { this.notice = error.message; }
    },
    goMapping() { this.page = 'mapping'; this.notice = ''; },
    async goAtlas(current) {
      this.page = 'atlas';
      this.atlasOpened = true;
      this.notice = '';
      try {
        await this.refreshDatasets();
        if (current) {
          const job = await (await fetch('/api/mapping')).json();
          const id = job.runDir?.split(/[\\/]/).pop();
          const candidate = id;
          if (this.datasets.some(item => item.id === candidate)) {
            this.selected = candidate;
            this.loadSelected();
            return;
          }
          this.notice = '当前任务尚无可投影的地理对齐地图，可在上方选择已有地图。';
        }
        if (!this.datasets.some(item => item.id === this.selected)) this.selected = this.datasets[0]?.id || '';
        if (!this.selected) this.notice = '还没有可显示的地图。';
        else if (!this.loaded && !this.notice) this.notice = '选择地图后点击“载入地图”，即可在高德卫星影像上查看。';
      } catch (error) { this.notice = error.message; }
    },
    async goPointcloud() {
      this.page = 'pointcloud';
      this.pointcloudOpened = true;
      this.notice = '';
      try {
        await this.refreshDatasets();
        if (!this.selected) {
          this.notice = '还没有可显示的地图。';
          return;
        }
        if (!this.loaded) this.loaded = this.selected;
      } catch (error) { this.notice = error.message; }
    },
    async refreshDatasets() {
      const response = await fetch('/api/datasets');
      if (!response.ok) throw Error('读取地图列表失败');
      this.datasets = await response.json();
      if (!this.datasets.some(item => item.id === this.selected)) this.selected = this.datasets[0]?.id || '';
    },
    async browseMap() {
      try {
        if (!this.folderPath) this.folderPath = (await (await fetch('/api/default-paths')).json()).maps;
        const picker = window.pywebview?.api;
        if (typeof picker?.choose_directory !== 'function') {
          this.showDirectoryInput = true;
          this.notice = '';
          return;
        }
        const directory = await picker.choose_directory('maps');
        if (!directory) return;
        await this.importMapFolder(directory);
      } catch (error) { this.notice = error.message; }
    },
    async importMapFolder(directory=this.folderPath.trim()) {
      this.folderPath = directory;
      if (!directory) {
        this.notice = '请输入地图文件夹的完整路径。';
        return;
      }
      try {
        this.notice = '正在读取地图…';
        const response = await fetch('/api/datasets/import', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({directory})});
        const result = await response.json();
        if (!response.ok) throw Error(result.detail || '读取地图失败');
        await this.refreshDatasets();
        this.selected = result.id;
        this.showDirectoryInput = false;
        this.folderPath = '';
        this.loadSelected();
      } catch (error) { this.showDirectoryInput = true; this.notice = error.message; }
    },
    cancelDirectoryInput() {
      this.showDirectoryInput = false;
      this.folderPath = '';
      this.notice = '';
    },
    loadSelected() {
      if (!this.selected) return;
      this.loaded = this.selected;
      this.notice = '';
    },
    labelFor(id) { return this.datasets.find(item => item.id === id)?.label || id; },
    wireMapping(event) {
      const link = event.target.contentDocument.querySelector('.mapping-heading a');
      if (link) {
        link.textContent = '在高德上查看建图结果 →';
        link.onclick = e => { e.preventDefault(); this.goAtlas(true); };
      }
    },
    wireAtlas(event) {
      const doc = event.target.contentDocument;
      for (const link of doc.querySelectorAll('.brand, .page-link')) {
        link.onclick = e => { e.preventDefault(); this.goMapping(); };
      }
      if (this.loaded.startsWith('web_')) {
        doc.querySelector('.session h2').textContent = '离线建图结果';
        doc.querySelector('.session p').textContent = this.loaded;
      }
    }
  }
}).component('AButton',Button).component('RadarChartOutlined',RadarChartOutlined)
  .component('EnvironmentOutlined',EnvironmentOutlined).component('DotChartOutlined',DotChartOutlined)
  .component('CarOutlined',CarOutlined).component('ApiOutlined',ApiOutlined)
  .component('AimOutlined',AimOutlined).component('ExportOutlined',ExportOutlined).mount('#studio');
