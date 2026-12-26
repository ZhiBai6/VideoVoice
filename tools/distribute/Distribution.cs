using System;
using System.Drawing;
using System.Windows.Forms;
using System.IO;
using System.Threading.Tasks;
using System.Diagnostics;
using System.Linq;

namespace VideoVoice.Distribution {
    class PanelForm : Form {
        TextBox source,baseline,output;
        ComboBox picker;
        Button export,make,oldBrowse,open,cancel;
        ProgressBar progress;
        Label status;
        Builder running;
        string resultFolder;
        readonly Color green=Color.FromArgb(8,127,114);
        readonly Color gray=Color.FromArgb(83,105,119);
        readonly string[] known={"","@clone","@speed","@three","@lite"};

        Label Caption(string text,int x,int y,int w,int h,float size,bool strong=false) {
            var c=new Label { Text=text,TextAlign=ContentAlignment.MiddleLeft,
                Font=new Font("Microsoft YaHei UI",size,strong?FontStyle.Bold:FontStyle.Regular),
                ForeColor=strong?ForeColor:gray,UseMnemonic=false };
            c.SetBounds(x,y,w,h);Controls.Add(c);return c;
        }
        Button ActionBtn(string title,int x,int y,int w,Action fn,bool primary=false) {
            var b=new Button {Text=title,Cursor=Cursors.Hand,FlatStyle=FlatStyle.Flat,BackColor=primary?green:Color.White,
                              ForeColor=primary?Color.White:green};
            b.FlatAppearance.BorderColor=primary?green:Color.FromArgb(186,212,210);
            b.SetBounds(x,y,w,34);b.Click+=delegate{fn();};Controls.Add(b);return b;
        }
        TextBox PathBox(int y) {
            var b=new TextBox{BorderStyle=BorderStyle.FixedSingle,AllowDrop=true};
            b.SetBounds(26,y+4,467,28);
            b.DragEnter+=delegate(object sender,DragEventArgs e) {
                if(e.Data.GetDataPresent(DataFormats.FileDrop)) e.Effect=DragDropEffects.Copy;};
            b.DragDrop+=delegate(object sender,DragEventArgs e) {
                string[] paths=e.Data.GetData(DataFormats.FileDrop) as string[];
                if(paths!=null && paths.Length>0)b.Text=paths[0];};
            Controls.Add(b);return b;
        }
        void Browse(TextBox field,bool old) {
            using(var d=new OpenFileDialog()) {
                d.Filter=old?"版本清单、旧版 ZIP 或程序|*.vvlist;*.zip;VideoVoice.exe":"VideoVoice 本体 ZIP 或程序|*.zip;VideoVoice.exe";
                if(d.ShowDialog()==DialogResult.OK) field.Text=d.FileName;
            }
        }

        internal PanelForm() {
            Text="VideoVoice 分发助手"; Font=new Font("Microsoft YaHei UI",9.5f);
            AutoScaleMode=AutoScaleMode.Dpi; AutoScaleDimensions=new SizeF(96,96);
            BackColor=Color.White; ForeColor=Color.FromArgb(27,48,65);
            FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
            ClientSize=new Size(620,485);StartPosition=FormStartPosition.CenterScreen;
            Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            Caption("VideoVoice  分发助手",24,15,380,37,16,true);
            Caption("仅打包变化的程序文件。模型、音色、草稿和历史记录都不会打包。",24,54,570,25,9.5f);
            Caption("1    新版本体 ZIP 或 VideoVoice.exe",24,86,566,26,10,true);
            source=PathBox(115);
            ActionBtn("选择新版",504,115,90,()=>Browse(source,false));
            string here=AppDomain.CurrentDomain.BaseDirectory;
            foreach(string path in new[]{Path.Combine(here,"VideoVoice-Windows-x64-Lite.zip"),
                        Path.Combine(here,"VideoVoice.exe"),Path.Combine(here,"VideoVoice","VideoVoice.exe")}) {
                if(File.Exists(path)) { source.Text=path;break; }
            }
            Caption("2    对方目前使用的版本",24,163,260,32,10,true);
            picker=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList};
            picker.Items.AddRange(new[]{"选择旧版清单、ZIP 或程序","音色克隆版","一键测速版","多引擎版","首版按需下载版"});
            picker.SetBounds(304,166,290,30);Controls.Add(picker);
            baseline=PathBox(202);
            oldBrowse=ActionBtn("选择旧版",504,202,90,()=>Browse(baseline,true));
            picker.SelectedIndexChanged+=delegate {
                oldBrowse.Enabled=baseline.Enabled=picker.SelectedIndex==0;
                baseline.Text=picker.SelectedIndex==0?"":"使用内置文件清单   ·   "+picker.Text;
            };
            picker.SelectedIndex=0;
            Caption("3    保存位置",24,248,566,26,10,true);
            output=PathBox(277);output.Text=Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            ActionBtn("更改位置",504,277,90,delegate {
                using(var d=new FolderBrowserDialog()) {
                    d.SelectedPath=output.Text;
                    if(d.ShowDialog()==DialogResult.OK) output.Text=d.SelectedPath;
                }
            });
            progress=new ProgressBar{Minimum=0,Maximum=100,Style=ProgressBarStyle.Continuous};
            progress.SetBounds(26,333,568,8);Controls.Add(progress);
            status=Caption("新设备请直接发送本体 ZIP。已有版本可选上次的清单或 ZIP，生成小更新包。",24,349,572,54,9.5f);
            export=ActionBtn("只导出新版清单",26,424,142,()=>Run(false));
            open=ActionBtn("打开结果",178,424,104,()=>Process.Start("explorer.exe","\""+resultFolder+"\""));
            open.Enabled=false;
            make=ActionBtn("生成更新包",444,424,150,()=>Run(true),true);
            cancel=ActionBtn("取消",345,424,90,delegate { if(running!=null) running.Stop=true; });
            cancel.Visible=false;
            FormClosing+=delegate(object sender,FormClosingEventArgs e){
                if(running!=null){running.Stop=true;e.Cancel=true;}
            };
        }
        async void Run(bool patch) {
            string from=source.Text.Trim().Trim('"');
            string prev=picker.SelectedIndex==0?baseline.Text.Trim().Trim('"'):known[picker.SelectedIndex];
            string save=output.Text.Trim().Trim('"');
            if(from.Length==0 || (patch && prev.Length==0)) {
                status.Text="请选择新版程序，生成更新包时还需指定对方的旧版本。";return;
            }
            running=new Builder();
            var op=running;
            progress.Value=0;
            foreach(Control c in Controls) if(c is Button || c is TextBox || c is ComboBox)c.Enabled=false;
            cancel.Enabled=true;cancel.Visible=true;resultFolder=null;
            op.Progress=(p,t)=>BeginInvoke((Action)delegate{ if(running==op){progress.Value=p;status.Text=t;} });
            try {
                string result=await Task.Run(()=>op.Run(from,patch?prev:null,save));
                resultFolder=op.Folder;progress.Value=100;status.Text=result+"   点击「打开结果」查看。";
            } catch(OperationCanceledException) { status.Text="已取消，原安装目录保持不变。"; }
            catch(Exception e) {status.Text=e.Message;}
            finally {
                running=null;
                foreach(Control c in Controls) if(c is Button || c is TextBox || c is ComboBox)c.Enabled=true;
                oldBrowse.Enabled=baseline.Enabled=picker.SelectedIndex==0;
                cancel.Visible=false;open.Enabled=resultFolder!=null;
            }
        }
    }
    static class Distribution {
        [STAThread]
        static int Main(string[] args) {
            if(args.Length==4 && args[0]=="--patch") {
                try {
                    var op=new Builder();
                    string summary=op.Run(args[1],args[2],args[3]);
                    using(var stdout=new StreamWriter(Console.OpenStandardOutput(),new System.Text.UTF8Encoding(false))) {
                        stdout.WriteLine(summary);
                        stdout.WriteLine(op.Folder);
                    }
                    return 0;
                } catch(Exception e) { Console.Error.WriteLine(e.ToString());return 1; }
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using(var window=new PanelForm()) {
                if(args.Length==2 && args[0]=="--preview") {
                    window.Opacity=0;
                    window.ShowInTaskbar=false;
                    window.Show();
                    Application.DoEvents();
                    using(var img=new Bitmap(window.Width,window.Height)){
                        window.DrawToBitmap(img,new Rectangle(0,0,window.Width,window.Height));
                        img.Save(args[1],System.Drawing.Imaging.ImageFormat.Png);
                    }
                    return 0;
                }
                Application.Run(window);
            }
            return 0;
        }
    }
}
