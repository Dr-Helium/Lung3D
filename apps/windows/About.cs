using System.Reflection;

internal sealed class About : Form
{
    public About()
    {
        Text = "关于 Lung3D";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterParent;
        ShowInTaskbar = MaximizeBox = MinimizeBox = false;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96, 96);
        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;
        BackColor = SystemColors.Window;
        ForeColor = SystemColors.WindowText;
        var stack = new TableLayoutPanel {
            ColumnCount = 1, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            Padding = new Padding(32, 24, 32, 22), Dock = DockStyle.Fill
        };
        using var source = Assembly.GetExecutingAssembly().GetManifestResourceStream("Lung3D.ico")!;
        using var icon = new Icon(source, 128, 128);
        var image = icon.ToBitmap();
        Disposed += (_, _) => image.Dispose();
        stack.Controls.Add(new PictureBox {
            Image = image, SizeMode = PictureBoxSizeMode.Zoom, Size = new Size(96, 96),
            Anchor = AnchorStyles.None, Margin = new Padding(0)
        });
        void Line(string text, float size, int gap, bool title = false, bool muted = false)
        {
            var font = new Font(Font.FontFamily, size, title ? FontStyle.Bold : FontStyle.Regular);
            Disposed += (_, _) => font.Dispose();
            stack.Controls.Add(new Label {
                Text = text, Font = font, AutoSize = true, TextAlign = ContentAlignment.MiddleCenter,
                Anchor = AnchorStyles.None, Margin = new Padding(0, gap, 0, 0),
                ForeColor = muted && !SystemInformation.HighContrast ? SystemColors.GrayText : ForeColor
            });
        }
        Line("Lung3D", 20, 6, title: true);
        Line($"版本 {Application.ProductVersion.Split('+')[0]} · Windows x64", 9, 4, muted: true);
        Line("在 Windows 上离线重建胸部 CT，", 10, 20);
        Line("对照查看肺血管、支气管、肺叶与肺段。", 10, 3);
        Line("仅供非商业研究，未经临床验证。", 10, 16);
        Line("请勿用于诊断、治疗或手术规划。", 10, 3);
        Line("© Dr.Helium", 9, 20, muted: true);
        Controls.Add(stack);
    }

    protected override bool ProcessDialogKey(Keys keyData)
    {
        if (keyData != Keys.Escape && keyData != Keys.Enter) return base.ProcessDialogKey(keyData);
        Close();
        return true;
    }
}
