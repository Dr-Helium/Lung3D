import Cocoa
let image = NSImage(size:NSSize(width:1024,height:1024))
image.lockFocus()
let base = NSBezierPath(roundedRect:NSRect(x:62,y:62,width:900,height:900),xRadius:200,yRadius:200)
NSGradient(starting:NSColor(srgbRed:0.05,green:0.11,blue:0.23,alpha:1),ending:NSColor(srgbRed:0.12,green:0.30,blue:0.39,alpha:1))!.draw(in:base,angle:90)
for side in [-1.0,1.0] {
    func point(_ x:Double,_ y:Double)->NSPoint {NSPoint(x:512+side*x,y:1024-y)}
    let lung = NSBezierPath()
    lung.move(to:point(56,357))
    lung.curve(to:point(348,677),controlPoint1:point(66,106),controlPoint2:point(301,366))
    lung.curve(to:point(57,687),controlPoint1:point(395,877),controlPoint2:point(245,766))
    lung.close()
    NSColor(srgbRed:0.24,green:0.86,blue:0.79,alpha:1).setFill()
    lung.fill()
    for (branch,width) in [([(0,194),(0,410),(176,539),(241,650)],42.0), ([(165,530),(160,404)],25), ([(180,544),(258,545)],24), ([(199,578),(133,640)],23)] {
        let path=NSBezierPath()
        for (i,p) in branch.enumerated(){
            let q=point(Double(p.0),Double(p.1))
            if i==0 {path.move(to:q)} else {path.line(to:q)}
        }
        path.lineJoinStyle = .round;path.lineCapStyle = .round;path.lineWidth=width
        NSColor.white.setStroke();path.stroke()
    }
}
image.unlockFocus()
let rep=NSBitmapImageRep(data:image.tiffRepresentation!)!
try rep.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:CommandLine.arguments[1]))
