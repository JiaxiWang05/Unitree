# G1 in a photo studio, from Unitree's public meshes (BSD-3) and our own mounts. G1_MODEL=FOLDER python scene.py OUT.png [place=chest|head|none] [light=full|rim|day|night] [w=] [h=] [az=] [el=] [dist=] [look=z] [lens=] [samples=] [pose=stand|wave]
import bpy, sys, math, os, xml.etree.ElementTree as ET
from mathutils import Quaternion, Vector, Matrix
O=dict(place="chest",light="night",w="900",h="1100",az="28",el="4",dist="3.4",look="1.05",side="0",lens="85",samples="64",pose="stand",sil="0"); O.update(a.split("=") for a in sys.argv[2:])
M=os.environ["G1_MODEL"].rstrip("/")+"/"; R=os.path.join(os.path.dirname(os.path.abspath(__file__)),"../../docs/stl/")
bpy.ops.wm.read_factory_settings(use_empty=True); S=bpy.context.scene
def mat(name,col,metal=0,rough=.4,coat=0,emit=None,es=0):
    m=bpy.data.materials.new(name);m.use_nodes=True;b=m.node_tree.nodes["Principled BSDF"];b.inputs["Base Color"].default_value=(*col,1);b.inputs["Metallic"].default_value=metal;b.inputs["Roughness"].default_value=rough;b.inputs["Coat Weight"].default_value=coat;b.inputs["Coat Roughness"].default_value=.08
    if emit:b.inputs["Emission Color"].default_value=(*emit,1);b.inputs["Emission Strength"].default_value=es
    return m
SHELL=mat("shell",(.62,.64,.66),.55,.32,.25);BLACK=mat("black",(.018,.019,.021),.1,.32,.5);PRINT=mat("print",(.03,.031,.034),0,.6);BRIO=mat("brio",(.012,.012,.014),.2,.35,.3);GLASS=mat("glass",(.004,.004,.006),0,.03,1);LENS=mat("lens",(.02,.03,.06),.6,.05,1);LED=mat("led",(1,1,1),0,.4,0,(.8,.92,1),9 if O["light"]!="rim" else 0)
angles={}
q=[float(x) for x in ET.parse(M+"g1.xml").getroot().find("keyframe/key").get("qpos").split()]
if O["pose"]=="wave": pass
root=ET.parse(M+"g1.xml").getroot();mesh={m.get("name") or m.get("file")[:-4]:m.get("file") for m in root.iter("mesh") if m.get("file")}
order=[j.get("name") for b in root.find("worldbody").iter("body") for j in b.findall("joint")];qj=dict(zip(order,q[7:]))
qj.update(left_shoulder_pitch_joint=.12,right_shoulder_pitch_joint=.12,left_shoulder_roll_joint=.16,right_shoulder_roll_joint=-.16,left_elbow_joint=1.0,right_elbow_joint=1.0)
def imp(path,m,world,scale=1,smooth=True,name=None):
    bpy.ops.wm.stl_import(filepath=path);o=bpy.context.object or bpy.context.selected_objects[0];o.data.transform(Matrix.Scale(scale,4));
    # one point per corner of the solid: only then does the light run smoothly over it
    import bmesh;bm=bmesh.new();bm.from_mesh(o.data);bmesh.ops.remove_doubles(bm,verts=bm.verts,dist=1e-5);bm.to_mesh(o.data);bm.free()
    o.matrix_world=world;o.data.materials.clear();o.data.materials.append(m)
    if smooth:
        o.data.shade_smooth();o.data.set_sharp_from_angle(angle=math.radians(32))
    return o
def vec(s,d):return [float(x) for x in s.split()] if s else d
TORSO=None
def walk(b,parent):
    global TORSO
    p=vec(b.get("pos"),[0,0,0]);r=Quaternion(vec(b.get("quat"),[1,0,0,0]));w=parent@Matrix.Translation(p)@r.to_matrix().to_4x4()
    j=b.find("joint")
    if j is not None and j.get("name") in qj:w=w@Matrix.Rotation(qj[j.get("name")],4,Vector(vec(j.get("axis"),[0,0,1])))
    if b.get("name")=="torso_link":TORSO=w
    for g in b.findall("geom"):
        if g.get("class")!="visual":continue
        gw=w@Matrix.Translation(vec(g.get("pos"),[0,0,0]))@Quaternion(vec(g.get("quat"),[1,0,0,0])).to_matrix().to_4x4()
        imp(M+"assets/"+mesh[g.get("mesh")],BLACK if g.get("material")=="black" else SHELL,gw)
    for c in b.findall("body"):walk(c,w)
walk(next(b for b in root.find("worldbody").findall("body")),Matrix.Identity(4))
def brio(world,centre,tilt):
    """The Logitech Brio: 102 x 27 x 27 mm, round ends, glass front."""
    w=world@Matrix.Translation(centre)@Matrix.Rotation(tilt,4,"Y")
    bpy.ops.mesh.primitive_cube_add(size=1);o=bpy.context.object;o.data.transform(Matrix.Diagonal((.025,.102,.028,1)));o.matrix_world=w;o.data.materials.append(BRIO);bv=o.modifiers.new("b","BEVEL");bv.width=.0115;bv.segments=10;o.data.shade_smooth()
    def disc(rad,depth,x,y,m):
        bpy.ops.mesh.primitive_cylinder_add(radius=rad,depth=depth,vertices=96);c=bpy.context.object;c.data.transform(Matrix.Rotation(math.pi/2,4,"Y"));c.matrix_world=w@Matrix.Translation((x,y,0));c.data.materials.append(m);v=c.modifiers.new("b","BEVEL");v.width=.0006;v.segments=3;c.data.shade_smooth();c.data.set_sharp_from_angle(angle=.6);return c
    disc(.0115,.004,.0125,0,GLASS);disc(.0072,.0046,.0128,0,LENS);disc(.0032,.005,.0130,0,GLASS);disc(.0018,.0035,.0122,.024,LED)
# the files in docs/stl are in the frame of the torso link, so nothing has to be moved here
if O["place"]=="chest":
    imp(R+"chest_mount.stl",PRINT,TORSO,.001);brio(TORSO,(.1516,0,.0963),0)
if O["place"]=="head":
    for f in("arch_foot_left","arch_foot_right","arch_crown"):imp(R+f+".stl",PRINT,TORSO,.001)
    brio(TORSO,(-.002,0,.5262),math.radians(-10))
z0=min((o.matrix_world@Vector(c)).z for o in S.objects if o.type=="MESH" for c in o.bound_box)
# camera
az,el,d=math.radians(float(O["az"])),math.radians(float(O["el"])),float(O["dist"]);t=Vector((0,float(O["side"]),float(O["look"])+z0))
cam=bpy.data.objects.new("cam",bpy.data.cameras.new("cam"));S.collection.objects.link(cam);S.camera=cam;cam.location=t+Vector((math.cos(az)*math.cos(el),math.sin(az)*math.cos(el),math.sin(el)))*d;cam.rotation_euler=(t-cam.location).to_track_quat("-Z","Y").to_euler();cam.data.lens=float(O["lens"]);cam.data.sensor_fit="VERTICAL";cam.data.sensor_height=36
def area(az_,z,dist,power,size,col=(1,1,1),sy=None):
    l=bpy.data.lights.new("a","AREA");l.energy=power;l.size=size;l.color=col
    if sy:l.shape="RECTANGLE";l.size_y=sy
    o=bpy.data.objects.new("a",l);S.collection.objects.link(o);a=az+math.radians(az_);o.location=Vector((math.cos(a)*dist,math.sin(a)*dist,z+z0));o.rotation_euler=(Vector((0,0,z0+1.0))-o.location).to_track_quat("-Z","Y").to_euler()
W=bpy.data.worlds.new("w");S.world=W;W.use_nodes=True;bg=W.node_tree.nodes["Background"]
if O["light"]=="day":
    bg.inputs[0].default_value=(1,1,1,1);bg.inputs[1].default_value=.55;area(-45,2.2,2.6,120,1.6);area(55,1.6,2.8,45,2.0);area(180,2.4,2.4,90,1.2);area(-120,1.4,2.4,50,.4,sy=2.2)
else:
    k=0 if O["light"]=="rim" else 1
    bg.inputs[0].default_value=(.8,.88,1,1);bg.inputs[1].default_value=.03 if k else .004
    area(138 if not k else 150,1.7,2.0,95 if k else 120,.3,(.93,.96,1),2.4);area(-138 if not k else -150,1.7,2.0,95 if k else 120,.3,(.93,.96,1),2.4)   # two strips behind: the edge of light
    if k:area(-48,1.9,2.3,66,.8,(1,.975,.94),1.9);area(30,2.4,2.6,16,1.8)
from bpy_extras.object_utils import world_to_camera_view as see
bpy.context.view_layer.update()
for n,p in(("chest",(.1516,0,.0963)),("head",(-.002,0,.5262)),("face",(.07,0,.42))):
    v=see(S,cam,TORSO@Vector(p));print("SPOT",n,round(v.x*100,2),round(100-v.y*100,2))
S.render.engine="CYCLES";S.cycles.samples=int(O["samples"]);S.cycles.use_denoising=True;S.render.film_transparent=True;S.render.resolution_x=int(O["w"]);S.render.resolution_y=int(O["h"]);S.view_settings.view_transform="AgX";S.view_settings.look="AgX - Medium High Contrast"
try:
    p=bpy.context.preferences.addons["cycles"].preferences;p.compute_device_type="METAL";p.get_devices();[setattr(x,"use",True) for x in p.devices];S.cycles.device="GPU"
except Exception as e:print("cpu",e)
S.render.image_settings.file_format="PNG";S.render.image_settings.color_mode="RGBA";S.render.filepath=os.path.abspath(sys.argv[1]);bpy.ops.render.render(write_still=True)
