const config=require('./config');
App({globalData:{baseUrl:config.baseUrl},onLaunch(){require('./utils/environment').activate(config.baseUrl);const version=wx.getAccountInfoSync().miniProgram.envVersion;if(version!=='develop'&&!/^https:\/\//.test(config.baseUrl)){this.globalData.baseUrl='';wx.showModal({title:'服务尚未配置',content:'体验版和正式版需要配置 HTTPS 后端地址。',showCancel:false})}}});
