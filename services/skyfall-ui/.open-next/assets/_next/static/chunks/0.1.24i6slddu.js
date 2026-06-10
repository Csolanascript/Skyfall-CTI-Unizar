(globalThis.TURBOPACK||(globalThis.TURBOPACK=[])).push(["object"==typeof document?document.currentScript:void 0,75361,(e,t,n)=>{t.exports=function(e){return 0===e?"x":1===e?"y":2===e?"z":"c"+(e+1)}},55203,(e,t,n)=>{let r=e.r(75361);t.exports=function(e){return function(t,n){let o=n&&n.indent||0,i=n&&void 0!==n.join?n.join:"\n",a=Array(o+1).join(" "),d=[];for(let n=0;n<e;++n){let e=r(n),o=0===n?"":a;d.push(o+t.replace(/{var}/g,e))}return d.join(i)}}},68559,(e,t,n)=>{let r=e.r(55203);function o(e,t){return`
${a(e,t)}
${i(e,t)}
return {Body: Body, Vector: Vector};
`}function i(e){let t=r(e),n=t("{var}",{join:", "});return`
function Body(${n}) {
  this.isPinned = false;
  this.pos = new Vector(${n});
  this.force = new Vector();
  this.velocity = new Vector();
  this.mass = 1;

  this.springCount = 0;
  this.springLength = 0;
}

Body.prototype.reset = function() {
  this.force.reset();
  this.springCount = 0;
  this.springLength = 0;
}

Body.prototype.setPosition = function (${n}) {
  ${t("this.pos.{var} = {var} || 0;",{indent:2})}
};`}function a(e,t){let n=r(e),o="";t&&(o=`${n("\n   var v{var};\nObject.defineProperty(this, '{var}', {\n  set: function(v) { \n    if (!Number.isFinite(v)) throw new Error('Cannot set non-numbers to {var}');\n    v{var} = v; \n  },\n  get: function() { return v{var}; }\n});")}`);let i=n("{var}",{join:", "});return`function Vector(${i}) {
  ${o}
    if (typeof arguments[0] === 'object') {
      // could be another vector
      let v = arguments[0];
      ${n('if (!Number.isFinite(v.{var})) throw new Error("Expected value is not a finite number at Vector constructor ({var})");',{indent:4})}
      ${n("this.{var} = v.{var};",{indent:4})}
    } else {
      ${n('this.{var} = typeof {var} === "number" ? {var} : 0;',{indent:4})}
    }
  }
  
  Vector.prototype.reset = function () {
    ${n("this.{var} = ",{join:""})}0;
  };`}t.exports=function(e,t){let{Body:n}=Function(o(e,t))();return n},t.exports.generateCreateBodyFunctionBody=o,t.exports.getVectorCode=a,t.exports.getBodyCode=i},70677,(e,t,n)=>{let r=e.r(55203),o=e.r(75361);function i(e){let t=r(e),n=Math.pow(2,e);return`
${s()}
${l(e)}
${a(e)}
${u(e)}
${d(e)}

function createQuadTree(options, random) {
  options = options || {};
  options.gravity = typeof options.gravity === 'number' ? options.gravity : -1;
  options.theta = typeof options.theta === 'number' ? options.theta : 0.8;

  var gravity = options.gravity;
  var updateQueue = [];
  var insertStack = new InsertStack();
  var theta = options.theta;

  var nodesCache = [];
  var currentInCache = 0;
  var root = newNode();

  return {
    insertBodies: insertBodies,

    /**
     * Gets root node if it is present
     */
    getRoot: function() {
      return root;
    },

    updateBodyForce: update,

    options: function(newOptions) {
      if (newOptions) {
        if (typeof newOptions.gravity === 'number') {
          gravity = newOptions.gravity;
        }
        if (typeof newOptions.theta === 'number') {
          theta = newOptions.theta;
        }

        return this;
      }

      return {
        gravity: gravity,
        theta: theta
      };
    }
  };

  function newNode() {
    // To avoid pressure on GC we reuse nodes.
    var node = nodesCache[currentInCache];
    if (node) {
${function(e){let t=[];for(let r=0;r<n;++r)t.push(`${e}quad${r} = null;`);return t.join("\n")}("      node.")}
      node.body = null;
      node.mass = ${t("node.mass_{var} = ",{join:""})}0;
      ${t("node.min_{var} = node.max_{var} = ",{join:""})}0;
    } else {
      node = new QuadNode();
      nodesCache[currentInCache] = node;
    }

    ++currentInCache;
    return node;
  }

  function update(sourceBody) {
    var queue = updateQueue;
    var v;
    ${t("var d{var};",{indent:4})}
    var r; 
    ${t("var f{var} = 0;",{indent:4})}
    var queueLength = 1;
    var shiftIdx = 0;
    var pushIdx = 1;

    queue[0] = root;

    while (queueLength) {
      var node = queue[shiftIdx];
      var body = node.body;

      queueLength -= 1;
      shiftIdx += 1;
      var differentBody = (body !== sourceBody);
      if (body && differentBody) {
        // If the current node is a leaf node (and it is not source body),
        // calculate the force exerted by the current node on body, and add this
        // amount to body's net force.
        ${t("d{var} = body.pos.{var} - sourceBody.pos.{var};",{indent:8})}
        r = Math.sqrt(${t("d{var} * d{var}",{join:" + "})});

        if (r === 0) {
          // Poor man's protection against zero distance.
          ${t("d{var} = (random.nextDouble() - 0.5) / 50;",{indent:10})}
          r = Math.sqrt(${t("d{var} * d{var}",{join:" + "})});
        }

        // This is standard gravitation force calculation but we divide
        // by r^3 to save two operations when normalizing force vector.
        v = gravity * body.mass * sourceBody.mass / (r * r * r);
        ${t("f{var} += v * d{var};",{indent:8})}
      } else if (differentBody) {
        // Otherwise, calculate the ratio s / r,  where s is the width of the region
        // represented by the internal node, and r is the distance between the body
        // and the node's center-of-mass
        ${t("d{var} = node.mass_{var} / node.mass - sourceBody.pos.{var};",{indent:8})}
        r = Math.sqrt(${t("d{var} * d{var}",{join:" + "})});

        if (r === 0) {
          // Sorry about code duplication. I don't want to create many functions
          // right away. Just want to see performance first.
          ${t("d{var} = (random.nextDouble() - 0.5) / 50;",{indent:10})}
          r = Math.sqrt(${t("d{var} * d{var}",{join:" + "})});
        }
        // If s / r < θ, treat this internal node as a single body, and calculate the
        // force it exerts on sourceBody, and add this amount to sourceBody's net force.
        if ((node.max_${o(0)} - node.min_${o(0)}) / r < theta) {
          // in the if statement above we consider node's width only
          // because the region was made into square during tree creation.
          // Thus there is no difference between using width or height.
          v = gravity * node.mass * sourceBody.mass / (r * r * r);
          ${t("f{var} += v * d{var};",{indent:10})}
        } else {
          // Otherwise, run the procedure recursively on each of the current node's children.

          // I intentionally unfolded this loop, to save several CPU cycles.
${function(){let e=Array(11).join(" "),t=[];for(let r=0;r<n;++r)t.push(e+`if (node.quad${r}) {`),t.push(e+`  queue[pushIdx] = node.quad${r};`),t.push(e+"  queueLength += 1;"),t.push(e+"  pushIdx += 1;"),t.push(e+"}");return t.join("\n")}()}
        }
      }
    }

    ${t("sourceBody.force.{var} += f{var};",{indent:4})}
  }

  function insertBodies(bodies) {
    ${t("var {var}min = Number.MAX_VALUE;",{indent:4})}
    ${t("var {var}max = Number.MIN_VALUE;",{indent:4})}
    var i = bodies.length;

    // To reduce quad tree depth we are looking for exact bounding box of all particles.
    while (i--) {
      var pos = bodies[i].pos;
      ${t("if (pos.{var} < {var}min) {var}min = pos.{var};",{indent:6})}
      ${t("if (pos.{var} > {var}max) {var}max = pos.{var};",{indent:6})}
    }

    // Makes the bounds square.
    var maxSideLength = -Infinity;
    ${t("if ({var}max - {var}min > maxSideLength) maxSideLength = {var}max - {var}min ;",{indent:4})}

    currentInCache = 0;
    root = newNode();
    ${t("root.min_{var} = {var}min;",{indent:4})}
    ${t("root.max_{var} = {var}min + maxSideLength;",{indent:4})}

    i = bodies.length - 1;
    if (i >= 0) {
      root.body = bodies[i];
    }
    while (i--) {
      insert(bodies[i], root);
    }
  }

  function insert(newBody) {
    insertStack.reset();
    insertStack.push(root, newBody);

    while (!insertStack.isEmpty()) {
      var stackItem = insertStack.pop();
      var node = stackItem.node;
      var body = stackItem.body;

      if (!node.body) {
        // This is internal node. Update the total mass of the node and center-of-mass.
        ${t("var {var} = body.pos.{var};",{indent:8})}
        node.mass += body.mass;
        ${t("node.mass_{var} += body.mass * {var};",{indent:8})}

        // Recursively insert the body in the appropriate quadrant.
        // But first find the appropriate quadrant.
        var quadIdx = 0; // Assume we are in the 0's quad.
        ${t("var min_{var} = node.min_{var};",{indent:8})}
        ${t("var max_{var} = (min_{var} + node.max_{var}) / 2;",{indent:8})}

${function(){let t=[],n=Array(9).join(" ");for(let r=0;r<e;++r)t.push(n+`if (${o(r)} > max_${o(r)}) {`),t.push(n+`  quadIdx = quadIdx + ${Math.pow(2,r)};`),t.push(n+`  min_${o(r)} = max_${o(r)};`),t.push(n+`  max_${o(r)} = node.max_${o(r)};`),t.push(n+"}");return t.join("\n")}()}

        var child = getChild(node, quadIdx);

        if (!child) {
          // The node is internal but this quadrant is not taken. Add
          // subnode to it.
          child = newNode();
          ${t("child.min_{var} = min_{var};",{indent:10})}
          ${t("child.max_{var} = max_{var};",{indent:10})}
          child.body = body;

          setChild(node, quadIdx, child);
        } else {
          // continue searching in this quadrant.
          insertStack.push(child, body);
        }
      } else {
        // We are trying to add to the leaf node.
        // We have to convert current leaf into internal node
        // and continue adding two nodes.
        var oldBody = node.body;
        node.body = null; // internal nodes do not cary bodies

        if (isSamePosition(oldBody.pos, body.pos)) {
          // Prevent infinite subdivision by bumping one node
          // anywhere in this quadrant
          var retriesCount = 3;
          do {
            var offset = random.nextDouble();
            ${t("var d{var} = (node.max_{var} - node.min_{var}) * offset;",{indent:12})}

            ${t("oldBody.pos.{var} = node.min_{var} + d{var};",{indent:12})}
            retriesCount -= 1;
            // Make sure we don't bump it out of the box. If we do, next iteration should fix it
          } while (retriesCount > 0 && isSamePosition(oldBody.pos, body.pos));

          if (retriesCount === 0 && isSamePosition(oldBody.pos, body.pos)) {
            // This is very bad, we ran out of precision.
            // if we do not return from the method we'll get into
            // infinite loop here. So we sacrifice correctness of layout, and keep the app running
            // Next layout iteration should get larger bounding box in the first step and fix this
            return;
          }
        }
        // Next iteration should subdivide node further.
        insertStack.push(node, oldBody);
        insertStack.push(node, body);
      }
    }
  }
}
return createQuadTree;

`}function a(e){let t=r(e);return`
  function isSamePosition(point1, point2) {
    ${t("var d{var} = Math.abs(point1.{var} - point2.{var});",{indent:2})}
  
    return ${t("d{var} < 1e-8",{join:" && "})};
  }  
`}function d(e){var t=Math.pow(2,e);return`
function setChild(node, idx, child) {
  ${function(){let e=[];for(let n=0;n<t;++n){let t=0===n?"  ":"  else ";e.push(`${t}if (idx === ${n}) node.quad${n} = child;`)}return e.join("\n")}()}
}`}function u(e){return`function getChild(node, idx) {
${function(){let t=[],n=Math.pow(2,e);for(let e=0;e<n;++e)t.push(`  if (idx === ${e}) return node.quad${e};`);return t.join("\n")}()}
  return null;
}`}function l(e){let t=r(e),n=Math.pow(2,e);return`
function QuadNode() {
  // body stored inside this node. In quad tree only leaf nodes (by construction)
  // contain bodies:
  this.body = null;

  // Child nodes are stored in quads. Each quad is presented by number:
  // 0 | 1
  // -----
  // 2 | 3
${function(e){let t=[];for(let r=0;r<n;++r)t.push(`${e}quad${r} = null;`);return t.join("\n")}("  this.")}

  // Total mass of current node
  this.mass = 0;

  // Center of mass coordinates
  ${t("this.mass_{var} = 0;",{indent:2})}

  // bounding box coordinates
  ${t("this.min_{var} = 0;",{indent:2})}
  ${t("this.max_{var} = 0;",{indent:2})}
}
`}function s(){return`
/**
 * Our implementation of QuadTree is non-recursive to avoid GC hit
 * This data structure represent stack of elements
 * which we are trying to insert into quad tree.
 */
function InsertStack () {
    this.stack = [];
    this.popIdx = 0;
}

InsertStack.prototype = {
    isEmpty: function() {
        return this.popIdx === 0;
    },
    push: function (node, body) {
        var item = this.stack[this.popIdx];
        if (!item) {
            // we are trying to avoid memory pressure: create new element
            // only when absolutely necessary
            this.stack[this.popIdx] = new InsertStackElement(node, body);
        } else {
            item.node = node;
            item.body = body;
        }
        ++this.popIdx;
    },
    pop: function () {
        if (this.popIdx > 0) {
            return this.stack[--this.popIdx];
        }
    },
    reset: function () {
        this.popIdx = 0;
    }
};

function InsertStackElement(node, body) {
    this.node = node; // QuadTree node
    this.body = body; // physical body which needs to be inserted to node
}
`}t.exports=function(e){return Function(i(e))()},t.exports.generateQuadTreeFunctionBody=i,t.exports.getInsertStackCode=s,t.exports.getQuadNodeCode=l,t.exports.isSamePosition=a,t.exports.getChildBodyCode=u,t.exports.setChildBodyCode=d},6205,(e,t,n)=>{t.exports=function(e){return Function("bodies","settings","random",o(e))},t.exports.generateFunctionBody=o;let r=e.r(55203);function o(e){let t=r(e);return`
  var boundingBox = {
    ${t("min_{var}: 0, max_{var}: 0,",{indent:4})}
  };

  return {
    box: boundingBox,

    update: updateBoundingBox,

    reset: resetBoundingBox,

    getBestNewPosition: function (neighbors) {
      var ${t("base_{var} = 0",{join:", "})};

      if (neighbors.length) {
        for (var i = 0; i < neighbors.length; ++i) {
          let neighborPos = neighbors[i].pos;
          ${t("base_{var} += neighborPos.{var};",{indent:10})}
        }

        ${t("base_{var} /= neighbors.length;",{indent:8})}
      } else {
        ${t("base_{var} = (boundingBox.min_{var} + boundingBox.max_{var}) / 2;",{indent:8})}
      }

      var springLength = settings.springLength;
      return {
        ${t("{var}: base_{var} + (random.nextDouble() - 0.5) * springLength,",{indent:8})}
      };
    }
  };

  function updateBoundingBox() {
    var i = bodies.length;
    if (i === 0) return; // No bodies - no borders.

    ${t("var max_{var} = -Infinity;",{indent:4})}
    ${t("var min_{var} = Infinity;",{indent:4})}

    while(i--) {
      // this is O(n), it could be done faster with quadtree, if we check the root node bounds
      var bodyPos = bodies[i].pos;
      ${t("if (bodyPos.{var} < min_{var}) min_{var} = bodyPos.{var};",{indent:6})}
      ${t("if (bodyPos.{var} > max_{var}) max_{var} = bodyPos.{var};",{indent:6})}
    }

    ${t("boundingBox.min_{var} = min_{var};",{indent:4})}
    ${t("boundingBox.max_{var} = max_{var};",{indent:4})}
  }

  function resetBoundingBox() {
    ${t("boundingBox.min_{var} = boundingBox.max_{var} = 0;",{indent:4})}
  }
`}},17469,(e,t,n)=>{let r=e.r(55203);function o(e){let t=r(e);return`
  if (!Number.isFinite(options.dragCoefficient)) throw new Error('dragCoefficient is not a finite number');

  return {
    update: function(body) {
      ${t("body.force.{var} -= options.dragCoefficient * body.velocity.{var};",{indent:6})}
    }
  };
`}t.exports=function(e){return Function("options",o(e))},t.exports.generateCreateDragForceFunctionBody=o},28051,(e,t,n)=>{let r=e.r(55203);function o(e){let t=r(e);return`
  if (!Number.isFinite(options.springCoefficient)) throw new Error('Spring coefficient is not a number');
  if (!Number.isFinite(options.springLength)) throw new Error('Spring length is not a number');

  return {
    /**
     * Updates forces acting on a spring
     */
    update: function (spring) {
      var body1 = spring.from;
      var body2 = spring.to;
      var length = spring.length < 0 ? options.springLength : spring.length;
      ${t("var d{var} = body2.pos.{var} - body1.pos.{var};",{indent:6})}
      var r = Math.sqrt(${t("d{var} * d{var}",{join:" + "})});

      if (r === 0) {
        ${t("d{var} = (random.nextDouble() - 0.5) / 50;",{indent:8})}
        r = Math.sqrt(${t("d{var} * d{var}",{join:" + "})});
      }

      var d = r - length;
      var coefficient = ((spring.coefficient > 0) ? spring.coefficient : options.springCoefficient) * d / r;

      ${t("body1.force.{var} += coefficient * d{var}",{indent:6})};
      body1.springCount += 1;
      body1.springLength += r;

      ${t("body2.force.{var} -= coefficient * d{var}",{indent:6})};
      body2.springCount += 1;
      body2.springLength += r;
    }
  };
`}t.exports=function(e){return Function("options","random",o(e))},t.exports.generateCreateSpringForceFunctionBody=o},58120,(e,t,n)=>{let r=e.r(55203);function o(e){let t=r(e);return`
  var length = bodies.length;
  if (length === 0) return 0;

  ${t("var d{var} = 0, t{var} = 0;",{indent:2})}

  for (var i = 0; i < length; ++i) {
    var body = bodies[i];
    if (body.isPinned) continue;

    if (adaptiveTimeStepWeight && body.springCount) {
      timeStep = (adaptiveTimeStepWeight * body.springLength/body.springCount);
    }

    var coeff = timeStep / body.mass;

    ${t("body.velocity.{var} += coeff * body.force.{var};",{indent:4})}
    ${t("var v{var} = body.velocity.{var};",{indent:4})}
    var v = Math.sqrt(${t("v{var} * v{var}",{join:" + "})});

    if (v > 1) {
      // We normalize it so that we move within timeStep range. 
      // for the case when v <= 1 - we let velocity to fade out.
      ${t("body.velocity.{var} = v{var} / v;",{indent:6})}
    }

    ${t("d{var} = timeStep * body.velocity.{var};",{indent:4})}

    ${t("body.pos.{var} += d{var};",{indent:4})}

    ${t("t{var} += Math.abs(d{var});",{indent:4})}
  }

  return (${t("t{var} * t{var}",{join:" + "})})/length;
`}t.exports=function(e){return Function("bodies","timeStep","adaptiveTimeStepWeight",o(e))},t.exports.generateIntegratorFunctionBody=o},2719,(e,t,n)=>{t.exports=function(e,t,n,r){this.from=e,this.to=t,this.length=n,this.coefficient=r}},29554,(e,t,n)=>{t.exports=function e(t,n){var r;if(t||(t={}),n){for(r in n)if(n.hasOwnProperty(r)){var o=t.hasOwnProperty(r),i=typeof n[r];o&&typeof t[r]===i?"object"===i&&(t[r]=e(t[r],n[r])):t[r]=n[r]}}return t}},60371,(e,t,n)=>{"use strict";t.exports=function(e){let t;var n,r=e;if(!r)throw Error("Eventify cannot use falsy object as events subject");let o=["on","fire","off"];for(let e=0;e<o.length;++e)if(r.hasOwnProperty(o[e]))throw Error("Subject cannot be eventified, since it already has property '"+o[e]+"'");let i=(n=e,t=Object.create(null),{on:function(e,r,o){if("function"!=typeof r)throw Error("callback is expected to be a function");let i=t[e];return i||(i=t[e]=[]),i.push({callback:r,ctx:o}),n},off:function(e,r){if(typeof e>"u")return t=Object.create(null),n;if(t[e])if("function"!=typeof r)delete t[e];else{let n=t[e];for(let e=0;e<n.length;++e)n[e].callback===r&&n.splice(e,1)}return n},fire:function(e){let r,o=t[e];if(!o)return n;arguments.length>1&&(r=Array.prototype.slice.call(arguments,1));for(let e=0;e<o.length;++e){let t=o[e];t.callback.apply(t.ctx,r)}return n}});return e.on=i.on,e.off=i.off,e.fire=i.fire,e}},28009,(e,t,n)=>{function r(e){return new o("number"==typeof e?e:+new Date)}function o(e){this.seed=e}function i(e){return Math.sqrt(2*Math.PI/e)*Math.pow(1/Math.E*(e+1/(12*e-1/(10*e))),e)}function a(){var e=this.seed;return e=0xb55a4f09^(e=(e=(e=(e=0xc761c23c^(e=e+0x7ed55d16+(e<<12)|0)^e>>>19)+0x165667b1+(e<<5)|0)+0xd3a2646c^e<<9)+0xfd7046c5+(e<<3)|0)^e>>>16,this.seed=e,(0xfffffff&e)/0x10000000}t.exports=r,t.exports.random=r,t.exports.randomIterator=function(e,t){var n=t||r();if("function"!=typeof n.next)throw Error("customRandom does not match expected API: next() function is missing");return{forEach:function(t){var r,o,i;for(r=e.length-1;r>0;--r)i=e[o=n.next(r+1)],e[o]=e[r],e[r]=i,t(i);e.length&&t(e[0])},shuffle:function(){var t,r,o;for(t=e.length-1;t>0;--t)o=e[r=n.next(t+1)],e[r]=e[t],e[t]=o;return e}}},o.prototype.next=function(e){return Math.floor(this.nextDouble()*e)},o.prototype.nextDouble=a,o.prototype.uniform=a,o.prototype.gaussian=function(){var e,t,n;do e=(t=2*this.nextDouble()-1)*t+(n=2*this.nextDouble()-1)*n;while(e>=1||0===e)return t*Math.sqrt(-2*Math.log(e)/e)},o.prototype.random=a,o.prototype.levy=function(){var e=Math.pow(i(2.5)*Math.sin(1.5*Math.PI/2)/(1.5*i(1.25)*1.189207115002721),.6666666666666666);return this.gaussian()*e/Math.pow(Math.abs(this.gaussian()),.6666666666666666)}},58842,(e,t,n)=>{t.exports=function(t){var n=e.r(2719),s=e.r(29554),c=e.r(60371);if(t){if(void 0!==t.springCoeff)throw Error("springCoeff was renamed to springCoefficient");if(void 0!==t.dragCoeff)throw Error("dragCoeff was renamed to dragCoefficient")}var f=l[(t=s(t,{springLength:10,springCoefficient:.8,gravity:-12,theta:.8,dragCoefficient:.9,timeStep:.5,adaptiveTimeStepWeight:0,dimensions:2,debug:!1})).dimensions];if(!f){var p=t.dimensions;f={Body:r(p,t.debug),createQuadTree:o(p),createBounds:i(p),createDragForce:a(p),createSpringForce:d(p),integrate:u(p)},l[p]=f}var h=f.Body,g=f.createQuadTree,y=f.createBounds,v=f.createDragForce,m=f.createSpringForce,b=f.integrate,k=e.r(28009).random(42),w=[],O=[],x=g(t,k),_=y(w,t,k),j=m(t,k),P=v(t),C=[],E=new Map,T=0;B("nbody",function(){if(0!==w.length){x.insertBodies(w);for(var e=w.length;e--;){var t=w[e];t.isPinned||(t.reset(),x.updateBodyForce(t),P.update(t))}}}),B("spring",function(){for(var e=O.length;e--;)j.update(O[e])});var D={bodies:w,quadTree:x,springs:O,settings:t,addForce:B,removeForce:function(e){var t=C.indexOf(E.get(e));t<0||(C.splice(t,1),E.delete(e))},getForces:function(){return E},step:function(){for(var e=0;e<C.length;++e)C[e](T);var n=b(w,t.timeStep,t.adaptiveTimeStepWeight);return T+=1,n},addBody:function(e){if(!e)throw Error("Body is required");return w.push(e),e},addBodyAt:function(e){if(!e)throw Error("Body position is required");var t=new h(e);return w.push(t),t},removeBody:function(e){if(e){var t=w.indexOf(e);if(!(t<0))return w.splice(t,1),0===w.length&&_.reset(),!0}},addSpring:function(e,t,r,o){if(!e||!t)throw Error("Cannot add null spring to force simulator");"number"!=typeof r&&(r=-1);var i=new n(e,t,r,o>=0?o:-1);return O.push(i),i},getTotalMovement:function(){return 0},removeSpring:function(e){if(e){var t=O.indexOf(e);if(t>-1)return O.splice(t,1),!0}},getBestNewBodyPosition:function(e){return _.getBestNewPosition(e)},getBBox:M,getBoundingBox:M,invalidateBBox:function(){console.warn("invalidateBBox() is deprecated, bounds always recomputed on `getBBox()` call")},gravity:function(e){return void 0!==e?(t.gravity=e,x.options({gravity:e}),this):t.gravity},theta:function(e){return void 0!==e?(t.theta=e,x.options({theta:e}),this):t.theta},random:k};return function(e,t){for(var n in e)!function(e,t,n){e.hasOwnProperty(n)&&"function"!=typeof t[n]&&(Number.isFinite(e[n])?t[n]=function(r){if(void 0!==r){if(!Number.isFinite(r))throw Error("Value of "+n+" should be a valid number.");return e[n]=r,t}return e[n]}:t[n]=function(r){return void 0!==r?(e[n]=r,t):e[n]})}(e,t,n)}(t,D),c(D),D;function M(){return _.update(),_.box}function B(e,t){if(E.has(e))throw Error("Force "+e+" is already added");E.set(e,t),C.push(t)}};var r=e.r(68559),o=e.r(70677),i=e.r(6205),a=e.r(17469),d=e.r(28051),u=e.r(58120),l={}},16891,(e,t,n)=>{t.exports=function(t,n){if(!t)throw Error("Graph structure cannot be undefined");var i=(n&&n.createSimulator||e.r(58842))(n);if(Array.isArray(n))throw Error("Physics settings is expected to be an object");var a=t.version>19?function(e){var n=t.getLinks(e);return n?1+n.size/3:1}:function(e){var n=t.getLinks(e);return n?1+n.length/3:1};n&&"function"==typeof n.nodeMass&&(a=n.nodeMass);var d=new Map,u={},l=0,s=i.settings.springTransform||o;l=0,t.forEachNode(function(e){y(e.id),l+=1}),t.forEachLink(v),t.on("changed",g);var c=!1,f={step:function(){if(0===l)return p(!0),!0;var e=i.step();f.lastMove=e,f.fire("step");var t=e/l<=.01;return p(t),t},getNodePosition:function(e){return b(e).pos},setNodePosition:function(e){var t=b(e);t.setPosition.apply(t,Array.prototype.slice.call(arguments,1))},getLinkPosition:function(e){var t=u[e];if(t)return{from:t.from.pos,to:t.to.pos}},getGraphRect:function(){return i.getBBox()},forEachBody:h,pinNode:function(e,t){b(e.id).isPinned=!!t},isNodePinned:function(e){return b(e.id).isPinned},dispose:function(){t.off("changed",g),f.fire("disposed")},getBody:function(e){return d.get(e)},getSpring:function(e,n){var r;if(void 0===n)r="object"!=typeof e?e:e.id;else{var o=t.hasLink(e,n);if(!o)return;r=o.id}return u[r]},getForceVectorLength:function(){var e=0,t=0;return h(function(n){e+=Math.abs(n.force.x),t+=Math.abs(n.force.y)}),Math.sqrt(e*e+t*t)},simulator:i,graph:t,lastMove:0};return r(f),f;function p(e){var t;c!==e&&(c=e,t=e,f.fire("stable",t))}function h(e){d.forEach(e)}function g(e){for(var n=0;n<e.length;++n){var r=e[n];"add"===r.changeType?(r.node&&y(r.node.id),r.link&&v(r.link)):"remove"===r.changeType&&(r.node&&function(e){var t=e.id,n=d.get(t);n&&(d.delete(t),i.removeBody(n))}(r.node),r.link&&function(e){var n=u[e.id];if(n){var r=t.getNode(e.fromId),o=t.getNode(e.toId);r&&m(r.id),o&&m(o.id),delete u[e.id],i.removeSpring(n)}}(r.link))}l=t.getNodesCount()}function y(e){var n=d.get(e);if(!n){var r,o=t.getNode(e);if(!o)throw Error("initBody() was called with unknown node id");var a=o.position;if(!a){var u=function(e){var t=[];if(!e.links)return t;for(var n=Math.min(e.links.length,2),r=0;r<n;++r){var o=e.links[r],i=o.fromId!==e.id?d.get(o.fromId):d.get(o.toId);i&&i.pos&&t.push(i)}return t}(o);a=i.getBestNewBodyPosition(u)}(n=i.addBodyAt(a)).id=e,d.set(e,n),m(e),(r=o)&&(r.isPinned||r.data&&r.data.isPinned)&&(n.isPinned=!0)}}function v(e){m(e.fromId),m(e.toId);var t=d.get(e.fromId),n=d.get(e.toId),r=i.addSpring(t,n,e.length);s(e,r),u[e.id]=r}function m(e){var t=d.get(e);if(t.mass=a(e),Number.isNaN(t.mass))throw Error("Node mass should be a number")}function b(e){var t=d.get(e);return t||(y(e),t=d.get(e)),t}},t.exports.simulator=e.r(58842);var r=e.r(60371);function o(){}},83990,e=>{"use strict";var t=e.i(72614),n=e.i(90072),r=n;let o=new r.Plane,i=new r.Vector2,a=new r.Vector3,d=new r.Vector2,u=new r.Vector2,l=new r.Vector3,s=new r.Vector3,c=new r.Matrix4,f=new r.Vector3,p=new r.Vector3,h=null,g=null,y=[];class v extends r.Controls{constructor(e,t,n=null){super(t,n),this.objects=e,this.recursive=!0,this.transformGroup=!1,this.rotateSpeed=1,this.raycaster=new r.Raycaster,this.mouseButtons={LEFT:r.MOUSE.PAN,MIDDLE:r.MOUSE.PAN,RIGHT:r.MOUSE.ROTATE},this.touches={ONE:r.TOUCH.PAN},this._onPointerMove=m.bind(this),this._onPointerDown=b.bind(this),this._onPointerCancel=k.bind(this),this._onContextMenu=w.bind(this),null!==n&&this.connect(n)}connect(e){super.connect(e),this.domElement.addEventListener("pointermove",this._onPointerMove),this.domElement.addEventListener("pointerdown",this._onPointerDown),this.domElement.addEventListener("pointerup",this._onPointerCancel),this.domElement.addEventListener("pointerleave",this._onPointerCancel),this.domElement.addEventListener("contextmenu",this._onContextMenu),this.domElement.style.touchAction="none"}disconnect(){this.domElement.removeEventListener("pointermove",this._onPointerMove),this.domElement.removeEventListener("pointerdown",this._onPointerDown),this.domElement.removeEventListener("pointerup",this._onPointerCancel),this.domElement.removeEventListener("pointerleave",this._onPointerCancel),this.domElement.removeEventListener("contextmenu",this._onContextMenu),this.domElement.style.touchAction="",this.domElement.style.cursor=""}dispose(){this.disconnect()}_updatePointer(e){let t=this.domElement.getBoundingClientRect();i.x=(e.clientX-t.left)/t.width*2-1,i.y=-(e.clientY-t.top)/t.height*2+1}_updateState(e){let t;if("touch"===e.pointerType)t=this.touches.ONE;else switch(e.button){case 0:t=this.mouseButtons.LEFT;break;case 1:t=this.mouseButtons.MIDDLE;break;case 2:t=this.mouseButtons.RIGHT;break;default:t=null}switch(t){case r.MOUSE.PAN:case r.TOUCH.PAN:this.state=0;break;case r.MOUSE.ROTATE:case r.TOUCH.ROTATE:this.state=1;break;default:this.state=-1}}}function m(e){let t=this.object,n=this.domElement,r=this.raycaster;if(!1!==this.enabled){if(this._updatePointer(e),r.setFromCamera(i,t),h)0===this.state?r.ray.intersectPlane(o,l)&&(h.position.copy(l.sub(a).applyMatrix4(c)),this.dispatchEvent({type:"drag",object:h})):1===this.state&&(d.subVectors(i,u).multiplyScalar(this.rotateSpeed),h.rotateOnWorldAxis(f,d.x),h.rotateOnWorldAxis(p.normalize(),-d.y),this.dispatchEvent({type:"drag",object:h})),u.copy(i);else if("mouse"===e.pointerType||"pen"===e.pointerType)if(y.length=0,r.setFromCamera(i,t),r.intersectObjects(this.objects,this.recursive,y),y.length>0){let e=y[0].object;o.setFromNormalAndCoplanarPoint(t.getWorldDirection(o.normal),s.setFromMatrixPosition(e.matrixWorld)),g!==e&&null!==g&&(this.dispatchEvent({type:"hoveroff",object:g}),n.style.cursor="auto",g=null),g!==e&&(this.dispatchEvent({type:"hoveron",object:e}),n.style.cursor="pointer",g=e)}else null!==g&&(this.dispatchEvent({type:"hoveroff",object:g}),n.style.cursor="auto",g=null);u.copy(i)}}function b(e){let t=this.object,n=this.domElement,r=this.raycaster;!1!==this.enabled&&(this._updatePointer(e),this._updateState(e),y.length=0,r.setFromCamera(i,t),r.intersectObjects(this.objects,this.recursive,y),y.length>0&&(h=!0===this.transformGroup?function e(t,n=null){return(t.isGroup&&(n=t),null===t.parent)?n:e(t.parent,n)}(y[0].object):y[0].object,o.setFromNormalAndCoplanarPoint(t.getWorldDirection(o.normal),s.setFromMatrixPosition(h.matrixWorld)),r.ray.intersectPlane(o,l)&&(0===this.state?(c.copy(h.parent.matrixWorld).invert(),a.copy(l).sub(s.setFromMatrixPosition(h.matrixWorld)),n.style.cursor="move",this.dispatchEvent({type:"dragstart",object:h})):1===this.state&&(f.set(0,1,0).applyQuaternion(t.quaternion).normalize(),p.set(1,0,0).applyQuaternion(t.quaternion).normalize(),n.style.cursor="move",this.dispatchEvent({type:"dragstart",object:h})))),u.copy(i))}function k(){!1!==this.enabled&&(h&&(this.dispatchEvent({type:"dragend",object:h}),h=null),this.domElement.style.cursor=g?"pointer":"auto",this.state=-1)}function w(e){!1!==this.enabled&&e.preventDefault()}var O=e.i(28990),x=e.i(48782),_=e.i(33936),j=e.i(17761),P=e.i(79608);function C(e,t){this.id=e,this.links=null,this.data=t}function E(e,t){e.links?e.links.add(t):e.links=new Set([t])}function T(e,t,n,r){this.fromId=e,this.toId=t,this.data=n,this.id=r}function D(e,t){return e.toString()+"👉 "+t.toString()}var M=e.i(16891),B=e.i(76273),L=e.i(10153),S=e.i(97253),A=e.i(27622),I=e.i(86441),R=e.i(1475),$=e.i(40802),N=e.i(50398);function F(e,t){(null==t||t>e.length)&&(t=e.length);for(var n=0,r=Array(t);n<t;n++)r[n]=e[n];return r}function z(e,t,n){if("function"==typeof e?e===t:e.has(t))return arguments.length<3?t:n;throw TypeError("Private element is not present on this object")}function U(e,t,n){return t=J(t),function(e,t){if(t&&("object"==typeof t||"function"==typeof t))return t;if(void 0!==t)throw TypeError("Derived constructors may only return object or undefined");if(void 0===e)throw ReferenceError("this hasn't been initialised - super() hasn't been called");return e}(e,Y()?Reflect.construct(t,n||[],J(e).constructor):t.apply(e,n))}function q(e,t){if(!(e instanceof t))throw TypeError("Cannot call a class as a function")}function G(e,t){return e.get(z(e,t))}function V(e,t,n){(function(e,t){if(t.has(e))throw TypeError("Cannot initialize the same private elements twice on an object")})(e,t),t.set(e,n)}function W(e,t,n){return e.set(z(e,t),n),n}function H(e,t,n){if(Y())return Reflect.construct.apply(null,arguments);var r=[null];return r.push.apply(r,t),new(e.bind.apply(e,r))}function Q(e,t,n){return t&&function(e,t){for(var n=0;n<t.length;n++){var r=t[n];r.enumerable=r.enumerable||!1,r.configurable=!0,"value"in r&&(r.writable=!0),Object.defineProperty(e,ei(r.key),r)}}(e.prototype,t),Object.defineProperty(e,"prototype",{writable:!1}),e}function Z(e,t,n){return(t=ei(t))in e?Object.defineProperty(e,t,{value:n,enumerable:!0,configurable:!0,writable:!0}):e[t]=n,e}function X(){return(X="u">typeof Reflect&&Reflect.get?Reflect.get.bind():function(e,t,n){var r=function(e,t){for(;!({}).hasOwnProperty.call(e,t)&&null!==(e=J(e)););return e}(e,t);if(r){var o=Object.getOwnPropertyDescriptor(r,t);return o.get?o.get.call(arguments.length<3?e:n):o.value}}).apply(null,arguments)}function J(e){return(J=Object.setPrototypeOf?Object.getPrototypeOf.bind():function(e){return e.__proto__||Object.getPrototypeOf(e)})(e)}function K(e,t){if("function"!=typeof t&&null!==t)throw TypeError("Super expression must either be null or a function");e.prototype=Object.create(t&&t.prototype,{constructor:{value:e,writable:!0,configurable:!0}}),Object.defineProperty(e,"prototype",{writable:!1}),t&&et(e,t)}function Y(){try{var e=!Boolean.prototype.valueOf.call(Reflect.construct(Boolean,[],function(){}))}catch(e){}return(Y=function(){return!!e})()}function ee(e,t){var n=Object.keys(e);if(Object.getOwnPropertySymbols){var r=Object.getOwnPropertySymbols(e);t&&(r=r.filter(function(t){return Object.getOwnPropertyDescriptor(e,t).enumerable})),n.push.apply(n,r)}return n}function et(e,t){return(et=Object.setPrototypeOf?Object.setPrototypeOf.bind():function(e,t){return e.__proto__=t,e})(e,t)}function en(e,t){return function(e){if(Array.isArray(e))return e}(e)||function(e,t){var n=null==e?null:"u">typeof Symbol&&e[Symbol.iterator]||e["@@iterator"];if(null!=n){var r,o,i,a,d=[],u=!0,l=!1;try{if(i=(n=n.call(e)).next,0===t);else for(;!(u=(r=i.call(n)).done)&&(d.push(r.value),d.length!==t);u=!0);}catch(e){l=!0,o=e}finally{try{if(!u&&null!=n.return&&(a=n.return(),Object(a)!==a))return}finally{if(l)throw o}}return d}}(e,t)||ed(e,t)||function(){throw TypeError("Invalid attempt to destructure non-iterable instance.\nIn order to be iterable, non-array objects must have a [Symbol.iterator]() method.")}()}function er(e,t,n,r){var o=X(J(e.prototype),t,n);return"function"==typeof o?function(e){return o.apply(n,e)}:o}function eo(e){return function(e){if(Array.isArray(e))return F(e)}(e)||function(e){if("u">typeof Symbol&&null!=e[Symbol.iterator]||null!=e["@@iterator"])return Array.from(e)}(e)||ed(e)||function(){throw TypeError("Invalid attempt to spread non-iterable instance.\nIn order to be iterable, non-array objects must have a [Symbol.iterator]() method.")}()}function ei(e){var t=function(e,t){if("object"!=typeof e||!e)return e;var n=e[Symbol.toPrimitive];if(void 0!==n){var r=n.call(e,t);if("object"!=typeof r)return r;throw TypeError("@@toPrimitive must return a primitive value.")}return("string"===t?String:Number)(e)}(e,"string");return"symbol"==typeof t?t:t+""}function ea(e){return(ea="function"==typeof Symbol&&"symbol"==typeof Symbol.iterator?function(e){return typeof e}:function(e){return e&&"function"==typeof Symbol&&e.constructor===Symbol&&e!==Symbol.prototype?"symbol":typeof e})(e)}function ed(e,t){if(e){if("string"==typeof e)return F(e,t);var n=({}).toString.call(e).slice(8,-1);return"Object"===n&&e.constructor&&(n=e.constructor.name),"Map"===n||"Set"===n?Array.from(e):"Arguments"===n||/^(?:Ui|I)nt(?:8|16|32)(?:Clamped)?Array$/.test(n)?F(e,t):void 0}}var eu=function(e){e instanceof Array?e.forEach(eu):(e.map&&e.map.dispose(),e.dispose())},el=function(e){e.geometry&&e.geometry.dispose(),e.material&&eu(e.material),e.texture&&e.texture.dispose(),e.children&&e.children.forEach(el)},es=function(e){for(;e.children.length;){var t=e.children[0];e.remove(t),el(t)}},ec=new WeakMap,ef=new WeakMap,ep=function(e){function t(e){var n,r=arguments.length>1&&void 0!==arguments[1]?arguments[1]:{},o=r.dataBindAttr,i=r.objBindAttr;return q(this,t),Z(n=U(this,t),"scene",void 0),V(n,ec,void 0),V(n,ef,void 0),n.scene=e,W(ec,n,void 0===o?"__data":o),W(ef,n,void 0===i?"__threeObj":i),n.onRemoveObj(function(){}),n}return K(t,e),Q(t,[{key:"onCreateObj",value:function(e){var n=this;return er(t,"onCreateObj",this)([function(t){var r=e(t);return t[G(ef,n)]=r,r[G(ec,n)]=t,n.scene.add(r),r}]),this}},{key:"onRemoveObj",value:function(e){var n=this;return er(t,"onRemoveObj",this)([function(r,o){var i=er(t,"getData",n)([r]);e(r,o),n.scene.remove(r),el(r),delete i[G(ef,n)]}]),this}}])}(I.default),eh=function(e){return isNaN(e)?parseInt((0,N.default)(e).toHex(),16):e},eg=function(e){return isNaN(e)?(0,N.default)(e).getAlpha():1},ey=(0,R.scaleOrdinal)($.schemePaired);function ev(e,t,n){t&&"string"==typeof n&&e.filter(function(e){return!e[n]}).forEach(function(e){e[n]=ey(t(e))})}var em=window.THREE?window.THREE:{Group:n.Group,Mesh:n.Mesh,MeshLambertMaterial:n.MeshLambertMaterial,Color:n.Color,BufferGeometry:n.BufferGeometry,BufferAttribute:n.BufferAttribute,Matrix4:n.Matrix4,Vector3:n.Vector3,SphereGeometry:n.SphereGeometry,CylinderGeometry:n.CylinderGeometry,TubeGeometry:n.TubeGeometry,ConeGeometry:n.ConeGeometry,Line:n.Line,LineBasicMaterial:n.LineBasicMaterial,QuadraticBezierCurve3:n.QuadraticBezierCurve3,CubicBezierCurve3:n.CubicBezierCurve3,Box3:n.Box3},eb={graph:function(e){let t,n;if("uniqueLinkId"in(e=e||{})&&(console.warn("ngraph.graph: Starting from version 0.14 `uniqueLinkId` is deprecated.\nUse `multigraph` option instead\n","\n","Note: there is also change in default behavior: From now on each graph\nis considered to be not a multigraph by default (each edge is unique)."),e.multigraph=e.uniqueLinkId),void 0===e.multigraph&&(e.multigraph=!1),"function"!=typeof Map)throw Error("ngraph.graph requires `Map` to be defined. Please polyfill it before using ngraph");var r,o,i=new Map,a=new Map,d={},u=0,l=e.multigraph?function(e,t,n){var r=D(e,t),o=d.hasOwnProperty(r);if(o||_(e,t)){o||(d[r]=0);var i="@"+ ++d[r];r=D(e+i,t+i)}return new T(e,t,n,r)}:function(e,t,n){var r=D(e,t),o=a.get(r);return o?(o.data=n,o):new T(e,t,n,r)},s=[],c=j,f=j,p=j,h=j,g={version:20,addNode:m,addLink:function(e,t,n){p();var r=b(e)||m(e),o=b(t)||m(t),i=l(e,t,n),d=a.has(i.id);return a.set(i.id,i),E(r,i),e!==t&&E(o,i),c(i,d?"update":"add"),h(),i},removeLink:function(e,t){return void 0!==t&&(e=_(e,t)),x(e)},removeNode:k,getNode:b,getNodeCount:w,getLinkCount:O,getEdgeCount:O,getLinksCount:O,getNodesCount:w,getLinks:function(e){var t=b(e);return t?t.links:null},forEachNode:B,forEachLinkedNode:function(e,t,n){var r=b(e);if(r&&r.links&&"function"==typeof t)if(n)return function(e,t,n){for(var r=e.values(),o=r.next();!o.done;){var a=o.value;if(a.fromId===t&&n(i.get(a.toId),a))return!0;o=r.next()}}(r.links,e,t);else return function(e,t,n){for(var r=e.values(),o=r.next();!o.done;){var a=o.value,d=a.fromId===t?a.toId:a.fromId;if(n(i.get(d),a))return!0;o=r.next()}}(r.links,e,t)},forEachLink:function(e){if("function"==typeof e)for(var t=a.values(),n=t.next();!n.done;){if(e(n.value))return!0;n=t.next()}},beginUpdate:p,endUpdate:h,clear:function(){p(),B(function(e){k(e.id)}),h()},hasLink:_,hasNode:b,getLink:_,getLinkById:function(e){if(void 0!==e)return a.get(e)}};return function(e){if(!e)throw Error("Eventify cannot use falsy object as events subject");let t=["on","fire","off"];for(let n=0;n<t.length;++n)if(e.hasOwnProperty(t[n]))throw Error("Subject cannot be eventified, since it already has property '"+t[n]+"'")}(g),r=g,n=Object.create(null),g.on=(t={on:function(e,t,o){if("function"!=typeof t)throw Error("callback is expected to be a function");let i=n[e];return i||(i=n[e]=[]),i.push({callback:t,ctx:o}),r},off:function(e,t){if(void 0===e)return n=Object.create(null),r;if(n[e])if("function"!=typeof t)delete n[e];else{let r=n[e];for(let e=0;e<r.length;++e)r[e].callback===t&&r.splice(e,1)}return r},fire:function(e){let t,o=n[e];if(!o)return r;arguments.length>1&&(t=Array.prototype.slice.call(arguments,1));for(let e=0;e<o.length;++e){let n=o[e];n.callback.apply(n.ctx,t)}return r}}).on,g.off=t.off,g.fire=t.fire,o=g.on,g.on=function(){return g.beginUpdate=p=P,g.endUpdate=h=M,c=y,f=v,g.on=o,o.apply(g,arguments)},g;function y(e,t){s.push({link:e,changeType:t})}function v(e,t){s.push({node:e,changeType:t})}function m(e,t){if(void 0===e)throw Error("Invalid node identifier");p();var n=b(e);return n?(n.data=t,f(n,"update")):(n=new C(e,t),f(n,"add")),i.set(e,n),h(),n}function b(e){return i.get(e)}function k(e){var t=b(e);if(!t)return!1;p();var n=t.links;return n&&(n.forEach(x),t.links=null),i.delete(e),f(t,"remove"),h(),!0}function w(){return i.size}function O(){return a.size}function x(e){if(!e||!a.get(e.id))return!1;p(),a.delete(e.id);var t=b(e.fromId),n=b(e.toId);return t&&t.links.delete(e),n&&n.links.delete(e),c(e,"remove"),h(),!0}function _(e,t){if(void 0!==e&&void 0!==t)return a.get(D(e,t))}function j(){}function P(){u+=1}function M(){0==(u-=1)&&s.length>0&&(g.fire("changed",s),s.length=0)}function B(e){if("function"!=typeof e)throw Error("Function is expected to iterate over graph nodes. You passed "+e);for(var t=i.values(),n=t.next();!n.done;){if(e(n.value))return!0;n=t.next()}}},forcelayout:M.default},ek=new em.BufferGeometry().setAttribute?"setAttribute":"addAttribute",ew=new em.BufferGeometry().applyMatrix4?"applyMatrix4":"applyMatrix",eO=function(e){var t=arguments.length>1&&void 0!==arguments[1]?arguments[1]:Object,n=arguments.length>2&&void 0!==arguments[2]&&arguments[2],r=function(t){function r(){var t;q(this,r);for(var o=arguments.length,i=Array(o),a=0;a<o;a++)i[a]=arguments[a];return(t=U(this,r,[].concat(i))).__kapsuleInstance=H(e,[].concat(eo(n?[t]:[]),i)),t}return K(r,t),Q(r)}(t);return Object.keys(e()).forEach(function(e){return r.prototype[e]=function(){var t,n=(t=this.__kapsuleInstance)[e].apply(t,arguments);return n===this.__kapsuleInstance?this:n}}),r}((0,B.default)({props:{jsonUrl:{onChange:function(e,t){var n=this;e&&!t.fetchingJson&&(t.fetchingJson=!0,t.onLoading(),fetch(e).then(function(e){return e.json()}).then(function(e){t.fetchingJson=!1,t.onFinishLoading(e),n.graphData(e)}))},triggerUpdate:!1},graphData:{default:{nodes:[],links:[]},onChange:function(e,t){t.engineRunning=!1}},numDimensions:{default:3,onChange:function(e,t){var n=t.d3ForceLayout.force("charge");function r(e,t){e.forEach(function(e){delete e[t],delete e["v".concat(t)]})}n&&n.strength(e>2?-60:-30),e<3&&r(t.graphData.nodes,"z"),e<2&&r(t.graphData.nodes,"y")}},dagMode:{onChange:function(e,t){e||"d3"!==t.forceEngine||(t.graphData.nodes||[]).forEach(function(e){return e.fx=e.fy=e.fz=void 0})}},dagLevelDistance:{},dagNodeFilter:{default:function(e){return!0}},onDagError:{triggerUpdate:!1},nodeRelSize:{default:4},nodeId:{default:"id"},nodeVal:{default:"val"},nodeResolution:{default:8},nodeColor:{default:"color"},nodeAutoColorBy:{},nodeOpacity:{default:.75},nodeVisibility:{default:!0},nodeThreeObject:{},nodeThreeObjectExtend:{default:!1},nodePositionUpdate:{triggerUpdate:!1},linkSource:{default:"source"},linkTarget:{default:"target"},linkVisibility:{default:!0},linkColor:{default:"color"},linkAutoColorBy:{},linkOpacity:{default:.2},linkWidth:{},linkResolution:{default:6},linkCurvature:{default:0,triggerUpdate:!1},linkCurveRotation:{default:0,triggerUpdate:!1},linkMaterial:{},linkThreeObject:{},linkThreeObjectExtend:{default:!1},linkPositionUpdate:{triggerUpdate:!1},linkDirectionalArrowLength:{default:0},linkDirectionalArrowColor:{},linkDirectionalArrowRelPos:{default:.5,triggerUpdate:!1},linkDirectionalArrowResolution:{default:8},linkDirectionalParticles:{default:0},linkDirectionalParticleSpeed:{default:.01,triggerUpdate:!1},linkDirectionalParticleOffset:{default:0,triggerUpdate:!1},linkDirectionalParticleWidth:{default:.5},linkDirectionalParticleColor:{},linkDirectionalParticleResolution:{default:4},linkDirectionalParticleThreeObject:{},forceEngine:{default:"d3"},d3AlphaMin:{default:0},d3AlphaDecay:{default:.0228,triggerUpdate:!1,onChange:function(e,t){t.d3ForceLayout.alphaDecay(e)}},d3AlphaTarget:{default:0,triggerUpdate:!1,onChange:function(e,t){t.d3ForceLayout.alphaTarget(e)}},d3VelocityDecay:{default:.4,triggerUpdate:!1,onChange:function(e,t){t.d3ForceLayout.velocityDecay(e)}},ngraphPhysics:{default:{timeStep:20,gravity:-1.2,theta:.8,springLength:30,springCoefficient:8e-4,dragCoefficient:.02}},warmupTicks:{default:0,triggerUpdate:!1},cooldownTicks:{default:1/0,triggerUpdate:!1},cooldownTime:{default:15e3,triggerUpdate:!1},onLoading:{default:function(){},triggerUpdate:!1},onFinishLoading:{default:function(){},triggerUpdate:!1},onUpdate:{default:function(){},triggerUpdate:!1},onFinishUpdate:{default:function(){},triggerUpdate:!1},onEngineTick:{default:function(){},triggerUpdate:!1},onEngineStop:{default:function(){},triggerUpdate:!1}},methods:{refresh:function(e){return e._flushObjects=!0,e._rerender(),this},d3Force:function(e,t,n){return void 0===n?e.d3ForceLayout.force(t):(e.d3ForceLayout.force(t,n),this)},d3ReheatSimulation:function(e){return e.d3ForceLayout.alpha(1),this.resetCountdown(),this},resetCountdown:function(e){return e.cntTicks=0,e.startTickTime=new Date,e.engineRunning=!0,this},tickFrame:function(e){var t,n,r,o,i,a,d,u,l,s,c="ngraph"!==e.forceEngine;return e.engineRunning&&(++e.cntTicks>e.cooldownTicks||new Date-e.startTickTime>e.cooldownTime||c&&e.d3AlphaMin>0&&e.d3ForceLayout.alpha()<e.d3AlphaMin?(e.engineRunning=!1,e.onEngineStop()):(e.layout[c?"tick":"step"](),e.onEngineTick()),t=(0,L.default)(e.nodeThreeObjectExtend),e.nodeDataMapper.entries().forEach(function(n){var r=en(n,2),o=r[0],i=r[1];if(i){var a=c?o:e.layout.getNodePosition(o[e.nodeId]),d=t(o);e.nodePositionUpdate&&e.nodePositionUpdate(d?i.children[0]:i,{x:a.x,y:a.y,z:a.z},o)&&!d||(i.position.x=a.x,i.position.y=a.y||0,i.position.z=a.z||0)}}),n=(0,L.default)(e.linkWidth),r=(0,L.default)(e.linkCurvature),o=(0,L.default)(e.linkCurveRotation),i=(0,L.default)(e.linkThreeObjectExtend),e.linkDataMapper.entries().forEach(function(t){var a=en(t,2),d=a[0],u=a[1];if(u){var l=c?d:e.layout.getLinkPosition(e.layout.graph.getLink(d.source,d.target).id),s=l[c?"source":"from"],f=l[c?"target":"to"];if(s&&f&&s.hasOwnProperty("x")&&f.hasOwnProperty("x")){!function(t){var n=c?t:e.layout.getLinkPosition(e.layout.graph.getLink(t.source,t.target).id),i=n[c?"source":"from"],a=n[c?"target":"to"];if(i&&a&&i.hasOwnProperty("x")&&a.hasOwnProperty("x")){var d=r(t);if(d){var u,l=new em.Vector3(i.x,i.y||0,i.z||0),s=new em.Vector3(a.x,a.y||0,a.z||0),f=l.distanceTo(s),p=o(t);if(f>0){var h=a.x-i.x,g=a.y-i.y||0,y=new em.Vector3().subVectors(s,l),v=y.clone().multiplyScalar(d).cross(0!==h||0!==g?new em.Vector3(0,0,1):new em.Vector3(0,1,0)).applyAxisAngle(y.normalize(),p).add(new em.Vector3().addVectors(l,s).divideScalar(2));u=new em.QuadraticBezierCurve3(l,v,s)}else{var m=70*d,b=-p,k=b+Math.PI/2;u=new em.CubicBezierCurve3(l,new em.Vector3(m*Math.cos(k),m*Math.sin(k),0).add(l),new em.Vector3(m*Math.cos(b),m*Math.sin(b),0).add(l),s)}t.__curve=u}else t.__curve=null}}(d);var p=i(d);if(!(e.linkPositionUpdate&&e.linkPositionUpdate(p?u.children[1]:u,{start:{x:s.x,y:s.y,z:s.z},end:{x:f.x,y:f.y,z:f.z}},d))||p){var h=d.__curve,g=u.children.length?u.children[0]:u;if("Line"===g.type){if(h){var y=h.getPoints(30);g.geometry.getAttribute("position").array.length!==3*y.length&&g.geometry[ek]("position",new em.BufferAttribute(new Float32Array(3*y.length),3)),g.geometry.setFromPoints(y)}else{var v=g.geometry.getAttribute("position");v&&v.array&&6===v.array.length||g.geometry[ek]("position",v=new em.BufferAttribute(new Float32Array(6),3)),v.array[0]=s.x,v.array[1]=s.y||0,v.array[2]=s.z||0,v.array[3]=f.x,v.array[4]=f.y||0,v.array[5]=f.z||0,v.needsUpdate=!0}g.geometry.computeBoundingSphere()}else if("Mesh"===g.type)if(h){g.geometry.type.match(/^Tube(Buffer)?Geometry$/)||(g.position.set(0,0,0),g.rotation.set(0,0,0),g.scale.set(1,1,1));var m=Math.ceil(10*n(d))/10,b=new em.TubeGeometry(h,30,m/2,e.linkResolution,!1);g.geometry.dispose(),g.geometry=b}else{if(!g.geometry.type.match(/^Cylinder(Buffer)?Geometry$/)){var k=Math.ceil(10*n(d))/10/2,w=new em.CylinderGeometry(k,k,1,e.linkResolution,1,!1);w[ew](new em.Matrix4().makeTranslation(0,.5,0)),w[ew](new em.Matrix4().makeRotationX(Math.PI/2)),g.geometry.dispose(),g.geometry=w}var O=new em.Vector3(s.x,s.y||0,s.z||0),x=new em.Vector3(f.x,f.y||0,f.z||0),_=O.distanceTo(x);g.position.x=O.x,g.position.y=O.y,g.position.z=O.z,g.scale.z=_,g.parent.localToWorld(x),g.lookAt(x)}}}}})),a=(0,L.default)(e.linkDirectionalArrowRelPos),d=(0,L.default)(e.linkDirectionalArrowLength),u=(0,L.default)(e.nodeVal),e.arrowDataMapper.entries().forEach(function(t){var n=en(t,2),r=n[0],o=n[1];if(o){var i=c?r:e.layout.getLinkPosition(e.layout.graph.getLink(r.source,r.target).id),l=i[c?"source":"from"],s=i[c?"target":"to"];if(l&&s&&l.hasOwnProperty("x")&&s.hasOwnProperty("x")){var f=Math.cbrt(Math.max(0,u(l)||1))*e.nodeRelSize,p=Math.cbrt(Math.max(0,u(s)||1))*e.nodeRelSize,h=d(r),g=a(r),y=r.__curve?function(e){return r.__curve.getPoint(e)}:function(e){var t=function(e,t,n,r){return t[e]+(n[e]-t[e])*r||0};return{x:t("x",l,s,e),y:t("y",l,s,e),z:t("z",l,s,e)}},v=r.__curve?r.__curve.getLength():Math.sqrt(["x","y","z"].map(function(e){return Math.pow((s[e]||0)-(l[e]||0),2)}).reduce(function(e,t){return e+t},0)),m=f+h+(v-f-p-h)*g,b=y(m/v),k=y((m-h)/v);["x","y","z"].forEach(function(e){return o.position[e]=k[e]});var w=H(em.Vector3,eo(["x","y","z"].map(function(e){return b[e]})));o.parent.localToWorld(w),o.lookAt(w)}}}),l=(0,L.default)(e.linkDirectionalParticleSpeed),s=(0,L.default)(e.linkDirectionalParticleOffset),e.graphData.links.forEach(function(t){var n=e.particlesDataMapper.getObj(t),r=n&&n.children,o=t.__singleHopPhotonsObj&&t.__singleHopPhotonsObj.children;if(o&&o.length||r&&r.length){var i=c?t:e.layout.getLinkPosition(e.layout.graph.getLink(t.source,t.target).id),a=i[c?"source":"from"],d=i[c?"target":"to"];if(a&&d&&a.hasOwnProperty("x")&&d.hasOwnProperty("x")){var u=l(t),f=Math.abs(s(t)),p=t.__curve?function(e){return t.__curve.getPoint(e)}:function(e){var t=function(e,t,n,r){return t[e]+(n[e]-t[e])*r||0};return{x:t("x",a,d,e),y:t("y",a,d,e),z:t("z",a,d,e)}};[].concat(eo(r||[]),eo(o||[])).forEach(function(e,t){var n="singleHopPhotons"===e.parent.__linkThreeObjType;if(e.hasOwnProperty("__progressRatio")||(e.__progressRatio=n?+(u<0):(t+f)/r.length),e.__progressRatio+=u,e.__progressRatio>=1||e.__progressRatio<0)if(n){e.parent.remove(e),es(e);return}else e.__progressRatio=e.__progressRatio%1,e.__progressRatio<0&&e.__progressRatio++;var o=p(e.__progressRatio);"SphereGeometry"!==e.geometry.type&&e.lookAt(o.x,o.y,o.z),["x","y","z"].forEach(function(t){return e.position[t]=o[t]})})}}}),this},emitParticle:function(e,t){if(t&&e.graphData.links.includes(t)){if(!t.__singleHopPhotonsObj){var n=new em.Group;n.__linkThreeObjType="singleHopPhotons",t.__singleHopPhotonsObj=n,e.graphScene.add(n)}var r=(0,L.default)(e.linkDirectionalParticleThreeObject)(t);if(r&&e.linkDirectionalParticleThreeObject===r&&(r=r.clone()),!r){var o=Math.ceil(10*(0,L.default)(e.linkDirectionalParticleWidth)(t))/10/2,i=e.linkDirectionalParticleResolution,a=new em.SphereGeometry(o,i,i),d=(0,L.default)(e.linkColor),u=(0,L.default)(e.linkDirectionalParticleColor)(t)||d(t)||"#f0f0f0",l=new em.Color(eh(u)),s=3*e.linkOpacity,c=new em.MeshLambertMaterial({color:l,transparent:!0,opacity:s});r=new em.Mesh(a,c)}t.__singleHopPhotonsObj.add(r)}return this},getGraphBbox:function(e){var t=arguments.length>1&&void 0!==arguments[1]?arguments[1]:function(){return!0};if(!e.initialised)return null;var n=function e(n){var r=[];if(n.geometry){n.geometry.computeBoundingBox();var o=new em.Box3;o.copy(n.geometry.boundingBox).applyMatrix4(n.matrixWorld),r.push(o)}return r.concat.apply(r,eo((n.children||[]).filter(function(e){return!e.hasOwnProperty("__graphObjType")||"node"===e.__graphObjType&&t(e.__data)}).map(e)))}(e.graphScene);return n.length?Object.assign.apply(Object,eo(["x","y","z"].map(function(e){return Z({},e,[(0,S.min)(n,function(t){return t.min[e]}),(0,A.max)(n,function(t){return t.max[e]})])}))):null}},stateInit:function(){return{d3ForceLayout:(0,x.forceSimulation)().force("link",(0,_.forceLink)()).force("charge",(0,j.forceManyBody)()).force("center",(0,P.forceCenter)()).force("dagRadial",null).stop(),engineRunning:!1}},init:function(e,t){t.graphScene=e,t.nodeDataMapper=new ep(e,{objBindAttr:"__threeObj"}),t.linkDataMapper=new ep(e,{objBindAttr:"__lineObj"}),t.arrowDataMapper=new ep(e,{objBindAttr:"__arrowObj"}),t.particlesDataMapper=new ep(e,{objBindAttr:"__photonsObj"})},update:function(e,t){var n=function(e){return e.some(function(e){return t.hasOwnProperty(e)})};if(e.engineRunning=!1,"function"==typeof e.onUpdate&&e.onUpdate(),null!==e.nodeAutoColorBy&&n(["nodeAutoColorBy","graphData","nodeColor"])&&ev(e.graphData.nodes,(0,L.default)(e.nodeAutoColorBy),e.nodeColor),null!==e.linkAutoColorBy&&n(["linkAutoColorBy","graphData","linkColor"])&&ev(e.graphData.links,(0,L.default)(e.linkAutoColorBy),e.linkColor),e._flushObjects||n(["graphData","nodeThreeObject","nodeThreeObjectExtend","nodeVal","nodeColor","nodeVisibility","nodeRelSize","nodeResolution","nodeOpacity"])){var r=(0,L.default)(e.nodeThreeObject),o=(0,L.default)(e.nodeThreeObjectExtend),i=(0,L.default)(e.nodeVal),a=(0,L.default)(e.nodeColor),d=(0,L.default)(e.nodeVisibility),u={},l={};(e._flushObjects||n(["nodeThreeObject","nodeThreeObjectExtend"]))&&e.nodeDataMapper.clear(),e.nodeDataMapper.onCreateObj(function(t){var n,i=r(t),a=o(t);return i&&e.nodeThreeObject===i&&(i=i.clone()),i&&!a?n=i:((n=new em.Mesh).__graphDefaultObj=!0,i&&a&&n.add(i)),n.__graphObjType="node",n}).onUpdateObj(function(t,n){if(t.__graphDefaultObj){var r=i(n)||1,o=Math.cbrt(r)*e.nodeRelSize,d=e.nodeResolution;t.geometry.type.match(/^Sphere(Buffer)?Geometry$/)&&t.geometry.parameters.radius===o&&t.geometry.parameters.widthSegments===d||(u.hasOwnProperty(r)||(u[r]=new em.SphereGeometry(o,d,d)),t.geometry.dispose(),t.geometry=u[r]);var s=a(n),c=new em.Color(eh(s||"#ffffaa")),f=e.nodeOpacity*eg(s);"MeshLambertMaterial"===t.material.type&&t.material.color.equals(c)&&t.material.opacity===f||(l.hasOwnProperty(s)||(l[s]=new em.MeshLambertMaterial({color:c,transparent:!0,opacity:f})),t.material.dispose(),t.material=l[s])}}).digest(e.graphData.nodes.filter(d))}if(e._flushObjects||n(["graphData","linkThreeObject","linkThreeObjectExtend","linkMaterial","linkColor","linkWidth","linkVisibility","linkResolution","linkOpacity","linkDirectionalArrowLength","linkDirectionalArrowColor","linkDirectionalArrowResolution","linkDirectionalParticles","linkDirectionalParticleWidth","linkDirectionalParticleColor","linkDirectionalParticleResolution","linkDirectionalParticleThreeObject"])){var s=(0,L.default)(e.linkThreeObject),c=(0,L.default)(e.linkThreeObjectExtend),f=(0,L.default)(e.linkMaterial),p=(0,L.default)(e.linkVisibility),h=(0,L.default)(e.linkColor),g=(0,L.default)(e.linkWidth),y={},v={},m={},b=e.graphData.links.filter(p);if((e._flushObjects||n(["linkThreeObject","linkThreeObjectExtend","linkWidth"]))&&e.linkDataMapper.clear(),e.linkDataMapper.onRemoveObj(function(e){var t=e.__data&&e.__data.__singleHopPhotonsObj;t&&(t.parent.remove(t),es(t),delete e.__data.__singleHopPhotonsObj)}).onCreateObj(function(t){var n,r,o=s(t),i=c(t);if(o&&e.linkThreeObject===o&&(o=o.clone()),!o||i)if(g(t))n=new em.Mesh;else{var a=new em.BufferGeometry;a[ek]("position",new em.BufferAttribute(new Float32Array(6),3)),n=new em.Line(a)}return o?i?((r=new em.Group).__graphDefaultObj=!0,r.add(n),r.add(o)):r=o:(r=n).__graphDefaultObj=!0,r.renderOrder=10,r.__graphObjType="link",r}).onUpdateObj(function(t,n){if(t.__graphDefaultObj){var r=t.children.length?t.children[0]:t,o=Math.ceil(10*g(n))/10,i=!!o;if(i){var a=o/2,d=e.linkResolution;if(!r.geometry.type.match(/^Cylinder(Buffer)?Geometry$/)||r.geometry.parameters.radiusTop!==a||r.geometry.parameters.radialSegments!==d){if(!y.hasOwnProperty(o)){var u=new em.CylinderGeometry(a,a,1,d,1,!1);u[ew](new em.Matrix4().makeTranslation(0,.5,0)),u[ew](new em.Matrix4().makeRotationX(Math.PI/2)),y[o]=u}r.geometry.dispose(),r.geometry=y[o]}}var l=f(n);if(l)r.material=l;else{var s=h(n),c=new em.Color(eh(s||"#f0f0f0")),p=e.linkOpacity*eg(s),b=i?"MeshLambertMaterial":"LineBasicMaterial";if(r.material.type!==b||!r.material.color.equals(c)||r.material.opacity!==p){var k=i?v:m;k.hasOwnProperty(s)||(k[s]=new em[b]({color:c,transparent:p<1,opacity:p,depthWrite:p>=1})),r.material.dispose(),r.material=k[s]}}}}).digest(b),e.linkDirectionalArrowLength||t.hasOwnProperty("linkDirectionalArrowLength")){var k=(0,L.default)(e.linkDirectionalArrowLength),w=(0,L.default)(e.linkDirectionalArrowColor);e.arrowDataMapper.onCreateObj(function(){var e=new em.Mesh(void 0,new em.MeshLambertMaterial({transparent:!0}));return e.__linkThreeObjType="arrow",e}).onUpdateObj(function(t,n){var r=k(n),o=e.linkDirectionalArrowResolution;if(!t.geometry.type.match(/^Cone(Buffer)?Geometry$/)||t.geometry.parameters.height!==r||t.geometry.parameters.radialSegments!==o){var i=new em.ConeGeometry(.25*r,r,o);i.translate(0,r/2,0),i.rotateX(Math.PI/2),t.geometry.dispose(),t.geometry=i}var a=w(n)||h(n)||"#f0f0f0";t.material.color=new em.Color(eh(a)),t.material.opacity=3*e.linkOpacity*eg(a)}).digest(b.filter(k))}if(e.linkDirectionalParticles||t.hasOwnProperty("linkDirectionalParticles")){var x=(0,L.default)(e.linkDirectionalParticles),_=(0,L.default)(e.linkDirectionalParticleWidth),j=(0,L.default)(e.linkDirectionalParticleColor),P=(0,L.default)(e.linkDirectionalParticleThreeObject),C={},E={};e.particlesDataMapper.onCreateObj(function(){var e=new em.Group;return e.__linkThreeObjType="photons",e.__photonDataMapper=new ep(e),e}).onUpdateObj(function(t,n){var r,o,i=!!t.children.length&&t.children[0],a=P(n);if(a)r=a.geometry,o=a.material;else{var d=Math.ceil(10*_(n))/10/2,u=e.linkDirectionalParticleResolution;i&&i.geometry.parameters.radius===d&&i.geometry.parameters.widthSegments===u?r=i.geometry:(E.hasOwnProperty(d)||(E[d]=new em.SphereGeometry(d,u,u)),r=E[d]);var l=j(n)||h(n)||"#f0f0f0",s=new em.Color(eh(l)),c=3*e.linkOpacity;i&&i.material.color.equals(s)&&i.material.opacity===c?o=i.material:(C.hasOwnProperty(l)||(C[l]=new em.MeshLambertMaterial({color:s,transparent:!0,opacity:c})),o=C[l])}i&&(i.geometry!==r&&i.geometry.dispose(),i.material!==o&&i.material.dispose());var f=Math.round(Math.abs(x(n)));t.__photonDataMapper.id(function(e){return e.idx}).onCreateObj(function(){return new em.Mesh(r,o)}).onUpdateObj(function(e){e.geometry=r,e.material=o}).digest(eo(Array(f)).map(function(e,t){return{idx:t}}))}).digest(b.filter(x))}}if(e._flushObjects=!1,n(["graphData","nodeId","linkSource","linkTarget","numDimensions","forceEngine","dagMode","dagNodeFilter","dagLevelDistance"])){e.engineRunning=!1,e.graphData.links.forEach(function(t){t.source=t[e.linkSource],t.target=t[e.linkTarget]});var T,D="ngraph"!==e.forceEngine;if(D){(T=e.d3ForceLayout).stop().alpha(1).numDimensions(e.numDimensions).nodes(e.graphData.nodes);var M=e.d3ForceLayout.force("link");M&&M.id(function(t){return t[e.nodeId]}).links(e.graphData.links);var B=e.dagMode&&function(e,t){var n=e.nodes,r=e.links,o=arguments.length>2&&void 0!==arguments[2]?arguments[2]:{},i=o.nodeFilter,a=void 0===i?function(){return!0}:i,d=o.onLoopError,u=void 0===d?function(e){throw"Invalid DAG structure! Found cycle in node path: ".concat(e.join(" -> "),".")}:d,l={};n.forEach(function(e){return l[t(e)]={data:e,out:[],depth:-1,skip:!a(e)}}),r.forEach(function(e){var n=e.source,r=e.target,o=u(n),i=u(r);if(!l.hasOwnProperty(o))throw"Missing source node with id: ".concat(o);if(!l.hasOwnProperty(i))throw"Missing target node with id: ".concat(i);var a=l[o],d=l[i];function u(e){return"object"===ea(e)?t(e):e}a.out.push(d)});var s=[];return function e(n){for(var r=arguments.length>1&&void 0!==arguments[1]?arguments[1]:[],o=arguments.length>2&&void 0!==arguments[2]?arguments[2]:0,i=0,a=n.length;i<a;i++)if(function(){var a=n[i];if(-1!==r.indexOf(a)){var d=[].concat(eo(r.slice(r.indexOf(a))),[a]).map(function(e){return t(e.data)});return s.some(function(e){return e.length===d.length&&e.every(function(e,t){return e===d[t]})})||(s.push(d),u(d)),1}o>a.depth&&(a.depth=o,e(a.out,[].concat(eo(r),[a]),o+ +!a.skip))}())continue}(Object.values(l)),Object.assign.apply(Object,[{}].concat(eo(Object.entries(l).filter(function(e){return!en(e,2)[1].skip}).map(function(e){var t=en(e,2);return Z({},t[0],t[1].depth)}))))}(e.graphData,function(t){return t[e.nodeId]},{nodeFilter:e.dagNodeFilter,onLoopError:e.onDagError||void 0}),S=Math.max.apply(Math,eo(Object.values(B||[]))),A=e.dagLevelDistance||e.graphData.nodes.length/(S||1)*2*(-1!==["radialin","radialout"].indexOf(e.dagMode)?.7:1);if(["lr","rl","td","bu","zin","zout"].includes(t.dagMode)){var I=["lr","rl"].includes(t.dagMode)?"fx":["td","bu"].includes(t.dagMode)?"fy":"fz";e.graphData.nodes.filter(e.dagNodeFilter).forEach(function(e){return delete e[I]})}if(["lr","rl","td","bu","zin","zout"].includes(e.dagMode)){var R=["rl","td","zout"].includes(e.dagMode),$=["lr","rl"].includes(e.dagMode)?"fx":["td","bu"].includes(e.dagMode)?"fy":"fz";e.graphData.nodes.filter(e.dagNodeFilter).forEach(function(t){return t[$]=(B[t[e.nodeId]]-S/2)*A*(R?-1:1)})}e.d3ForceLayout.force("dagRadial",-1!==["radialin","radialout"].indexOf(e.dagMode)?(0,O.forceRadial)(function(t){var n=B[t[e.nodeId]]||-1;return("radialin"===e.dagMode?S-n:n)*A}).strength(function(t){return+!!e.dagNodeFilter(t)}):null)}else{var N=eb.graph();e.graphData.nodes.forEach(function(t){N.addNode(t[e.nodeId])}),e.graphData.links.forEach(function(e){N.addLink(e.source,e.target)}),(T=eb.forcelayout(N,function(e){for(var t=1;t<arguments.length;t++){var n=null!=arguments[t]?arguments[t]:{};t%2?ee(Object(n),!0).forEach(function(t){Z(e,t,n[t])}):Object.getOwnPropertyDescriptors?Object.defineProperties(e,Object.getOwnPropertyDescriptors(n)):ee(Object(n)).forEach(function(t){Object.defineProperty(e,t,Object.getOwnPropertyDescriptor(n,t))})}return e}({dimensions:e.numDimensions},e.ngraphPhysics))).graph=N}for(var F=0;F<e.warmupTicks&&!(D&&e.d3AlphaMin>0&&e.d3ForceLayout.alpha()<e.d3AlphaMin);F++)T[D?"tick":"step"]();e.layout=T,this.resetCountdown()}e.engineRunning=!0,e.onFinishUpdate()}}),(window.THREE?window.THREE:{Group:n.Group}).Group,!0),ex=e.i(59820);function e_(e,t){(null==t||t>e.length)&&(t=e.length);for(var n=0,r=Array(t);n<t;n++)r[n]=e[n];return r}function ej(e,t,n){var r;return(t="symbol"==typeof(r=function(e,t){if("object"!=typeof e||!e)return e;var n=e[Symbol.toPrimitive];if(void 0!==n){var r=n.call(e,t);if("object"!=typeof r)return r;throw TypeError("@@toPrimitive must return a primitive value.")}return("string"===t?String:Number)(e)}(t,"string"))?r:r+"")in e?Object.defineProperty(e,t,{value:n,enumerable:!0,configurable:!0,writable:!0}):e[t]=n,e}function eP(e,t){var n=Object.keys(e);if(Object.getOwnPropertySymbols){var r=Object.getOwnPropertySymbols(e);t&&(r=r.filter(function(t){return Object.getOwnPropertyDescriptor(e,t).enumerable})),n.push.apply(n,r)}return n}function eC(e){for(var t=1;t<arguments.length;t++){var n=null!=arguments[t]?arguments[t]:{};t%2?eP(Object(n),!0).forEach(function(t){ej(e,t,n[t])}):Object.getOwnPropertyDescriptors?Object.defineProperties(e,Object.getOwnPropertyDescriptors(n)):eP(Object(n)).forEach(function(t){Object.defineProperty(e,t,Object.getOwnPropertyDescriptor(n,t))})}return e}function eE(e){return function(e){if(Array.isArray(e))return e_(e)}(e)||function(e){if("u">typeof Symbol&&null!=e[Symbol.iterator]||null!=e["@@iterator"])return Array.from(e)}(e)||function(e){if(e){if("string"==typeof e)return e_(e,void 0);var t=({}).toString.call(e).slice(8,-1);return"Object"===t&&e.constructor&&(t=e.constructor.name),"Map"===t||"Set"===t?Array.from(e):"Arguments"===t||/^(?:Ui|I)nt(?:8|16|32)(?:Clamped)?Array$/.test(t)?e_(e,void 0):void 0}}(e)||function(){throw TypeError("Invalid attempt to spread non-iterable instance.\nIn order to be iterable, non-array objects must have a [Symbol.iterator]() method.")}()}function eT(e,t){var n=new t;return n._destructor&&n._destructor(),{linkProp:function(t){return{default:n[t](),onChange:function(n,r){r[e][t](n)},triggerUpdate:!1}},linkMethod:function(t){return function(n){for(var r=n[e],o=arguments.length,i=Array(o>1?o-1:0),a=1;a<o;a++)i[a-1]=arguments[a];var d=r[t].apply(r,i);return d===r?this:d}}}}!function(e,t){void 0===t&&(t={});var n=t.insertAt;if("u">typeof document){var r=document.head||document.getElementsByTagName("head")[0],o=document.createElement("style");o.type="text/css","top"===n&&r.firstChild?r.insertBefore(o,r.firstChild):r.appendChild(o),o.styleSheet?o.styleSheet.cssText=e:o.appendChild(document.createTextNode(e))}}(".graph-info-msg {\n  top: 50%;\n  width: 100%;\n  text-align: center;\n  color: lavender;\n  opacity: 0.7;\n  font-size: 22px;\n  position: absolute;\n  font-family: Sans-serif;\n}\n\n.scene-container .clickable {\n  cursor: pointer;\n}\n\n.scene-container .grabbable {\n  cursor: move;\n  cursor: grab;\n  cursor: -moz-grab;\n  cursor: -webkit-grab;\n}\n\n.scene-container .grabbable:active {\n  cursor: grabbing;\n  cursor: -moz-grabbing;\n  cursor: -webkit-grabbing;\n}");var eD=window.THREE?window.THREE:{AmbientLight:n.AmbientLight,DirectionalLight:n.DirectionalLight,REVISION:n.REVISION},eM=eT("forceGraph",eO),eB=Object.assign.apply(Object,eE(["jsonUrl","graphData","numDimensions","dagMode","dagLevelDistance","dagNodeFilter","onDagError","nodeRelSize","nodeId","nodeVal","nodeResolution","nodeColor","nodeAutoColorBy","nodeOpacity","nodeVisibility","nodeThreeObject","nodeThreeObjectExtend","nodePositionUpdate","linkSource","linkTarget","linkVisibility","linkColor","linkAutoColorBy","linkOpacity","linkWidth","linkResolution","linkCurvature","linkCurveRotation","linkMaterial","linkThreeObject","linkThreeObjectExtend","linkPositionUpdate","linkDirectionalArrowLength","linkDirectionalArrowColor","linkDirectionalArrowRelPos","linkDirectionalArrowResolution","linkDirectionalParticles","linkDirectionalParticleSpeed","linkDirectionalParticleOffset","linkDirectionalParticleWidth","linkDirectionalParticleColor","linkDirectionalParticleResolution","linkDirectionalParticleThreeObject","forceEngine","d3AlphaDecay","d3VelocityDecay","d3AlphaMin","ngraphPhysics","warmupTicks","cooldownTicks","cooldownTime","onEngineTick","onEngineStop"].map(function(e){return ej({},e,eM.linkProp(e))}))),eL=Object.assign.apply(Object,eE(["refresh","getGraphBbox","d3Force","d3ReheatSimulation","emitParticle"].map(function(e){return ej({},e,eM.linkMethod(e))}))),eS=eT("renderObjs",ex.default),eA=Object.assign.apply(Object,eE(["width","height","backgroundColor","showNavInfo","enablePointerInteraction"].map(function(e){return ej({},e,eS.linkProp(e))}))),eI=Object.assign.apply(Object,eE(["lights","cameraPosition","postProcessingComposer"].map(function(e){return ej({},e,eS.linkMethod(e))})).concat([{graph2ScreenCoords:eS.linkMethod("getScreenCoords"),screen2GraphCoords:eS.linkMethod("getSceneCoords")}])),eR=(0,B.default)({props:eC(eC({nodeLabel:{default:"name",triggerUpdate:!1},linkLabel:{default:"name",triggerUpdate:!1},linkHoverPrecision:{default:1,onChange:function(e,t){return t.renderObjs.lineHoverPrecision(e)},triggerUpdate:!1},enableNavigationControls:{default:!0,onChange:function(e,t){var n=t.renderObjs.controls();n&&(n.enabled=e,e&&n.domElement&&n.domElement.dispatchEvent(new PointerEvent("pointerup")))},triggerUpdate:!1},enableNodeDrag:{default:!0,triggerUpdate:!1},onNodeDrag:{default:function(){},triggerUpdate:!1},onNodeDragEnd:{default:function(){},triggerUpdate:!1},onNodeClick:{triggerUpdate:!1},onNodeRightClick:{triggerUpdate:!1},onNodeHover:{triggerUpdate:!1},onLinkClick:{triggerUpdate:!1},onLinkRightClick:{triggerUpdate:!1},onLinkHover:{triggerUpdate:!1},onBackgroundClick:{triggerUpdate:!1},onBackgroundRightClick:{triggerUpdate:!1},showPointerCursor:{default:!0,triggerUpdate:!1}},eB),eA),methods:eC(eC({zoomToFit:function(e,t,n){for(var r,o=arguments.length,i=Array(o>3?o-3:0),a=3;a<o;a++)i[a-3]=arguments[a];return e.renderObjs.fitToBbox((r=e.forceGraph).getGraphBbox.apply(r,i),t,n),this},pauseAnimation:function(e){return null!==e.animationFrameRequestId&&(cancelAnimationFrame(e.animationFrameRequestId),e.animationFrameRequestId=null),this},resumeAnimation:function(e){return null===e.animationFrameRequestId&&this._animationCycle(),this},_animationCycle:function(e){e.enablePointerInteraction&&(this.renderer().domElement.style.cursor=null),e.forceGraph.tickFrame(),e.renderObjs.tick(),e.animationFrameRequestId=requestAnimationFrame(this._animationCycle)},scene:function(e){return e.renderObjs.scene()},camera:function(e){return e.renderObjs.camera()},renderer:function(e){return e.renderObjs.renderer()},controls:function(e){return e.renderObjs.controls()},_destructor:function(e){var t,n;this.pauseAnimation(),this.graphData({nodes:[],links:[]}),null==(t=(n=e.forceGraph)._destructor)||t.call(n),e.renderObjs._destructor()}},eL),eI),stateInit:function(e){var t=e.controlType,n=e.rendererConfig,r=e.extraRenderers,o=new eO;return{forceGraph:o,renderObjs:(0,ex.default)({controlType:t,rendererConfig:n,extraRenderers:r}).objects([o]).lights([new eD.AmbientLight(0xcccccc,Math.PI),new eD.DirectionalLight(0xffffff,.6*Math.PI)])}},init:function(e,t){e.innerHTML="",e.appendChild(t.container=document.createElement("div")),t.container.style.position="relative";var n,r=document.createElement("div");t.container.appendChild(r),t.renderObjs(r);var o=t.renderObjs.camera(),i=t.renderObjs.renderer(),a=t.renderObjs.controls();a.enabled=!!t.enableNavigationControls,t.lastSetCameraZ=o.position.z,t.container.appendChild(n=document.createElement("div")),n.className="graph-info-msg",n.textContent="",t.forceGraph.onLoading(function(){n.textContent="Loading..."}).onFinishLoading(function(){n.textContent=""}).onUpdate(function(){t.graphData=t.forceGraph.graphData(),0===o.position.x&&0===o.position.y&&o.position.z===t.lastSetCameraZ&&t.graphData.nodes.length&&(o.lookAt(t.forceGraph.position),t.lastSetCameraZ=o.position.z=170*Math.cbrt(t.graphData.nodes.length))}).onFinishUpdate(function(){if(t._dragControls){var e=t.graphData.nodes.find(function(e){return e.__initialFixedPos&&!e.__disposeControlsAfterDrag});e?e.__disposeControlsAfterDrag=!0:t._dragControls.dispose(),t._dragControls=void 0}if(t.enableNodeDrag&&t.enablePointerInteraction&&"d3"===t.forceEngine){var n=t._dragControls=new v(t.graphData.nodes.map(function(e){return e.__threeObj}).filter(function(e){return e}),o,i.domElement);n.addEventListener("dragstart",function(e){var t=e$(e.object);if(t){a.enabled=!1,e.object.__initialPos=e.object.position.clone(),e.object.__prevPos=e.object.position.clone();var n=t.__data;n.__initialFixedPos||(n.__initialFixedPos={fx:n.fx,fy:n.fy,fz:n.fz}),n.__initialPos||(n.__initialPos={x:n.x,y:n.y,z:n.z}),["x","y","z"].forEach(function(e){return n["f".concat(e)]=n[e]}),i.domElement.classList.add("grabbable")}}),n.addEventListener("drag",function(e){var n=e$(e.object);if(n){if(!e.object.hasOwnProperty("__graphObjType")){var r=e.object.__initialPos,o=e.object.__prevPos,i=e.object.position;n.position.add(i.clone().sub(o)),o.copy(i),i.copy(r)}var a=n.__data,d=n.position,u={x:d.x-a.x,y:d.y-a.y,z:d.z-a.z};["x","y","z"].forEach(function(e){return a["f".concat(e)]=a[e]=d[e]}),t.forceGraph.d3AlphaTarget(.3).resetCountdown(),a.__dragged=!0,t.onNodeDrag(a,u)}}),n.addEventListener("dragend",function(e){var r,o=e$(e.object);if(o){delete e.object.__initialPos,delete e.object.__prevPos;var d=o.__data;d.__disposeControlsAfterDrag&&(n.dispose(),delete d.__disposeControlsAfterDrag);var u=d.__initialFixedPos,l=d.__initialPos,s={x:l.x-d.x,y:l.y-d.y,z:l.z-d.z};u&&(["x","y","z"].forEach(function(e){var t="f".concat(e);void 0===u[t]&&delete d[t]}),delete d.__initialFixedPos,delete d.__initialPos,d.__dragged&&(delete d.__dragged,t.onNodeDragEnd(d,s))),t.forceGraph.d3AlphaTarget(0).resetCountdown(),t.enableNavigationControls&&(a.enabled=!0,a._status&&(null==(r=a._onPointerCancel)||r.call(a)),a.domElement&&a.domElement.ownerDocument&&a.domElement.ownerDocument.dispatchEvent(new PointerEvent("pointerup",{pointerType:"touch"}))),i.domElement.classList.remove("grabbable")}})}}),eD.REVISION<155&&(t.renderObjs.renderer().useLegacyLights=!1),t.renderObjs.hoverOrderComparator(function(e,t){var n=e$(e);if(!n)return 1;var r=e$(t);if(!r)return -1;var o=function(e){return"node"===e.__graphObjType};return o(r)-o(n)}).tooltipContent(function(e){var n=e$(e);return n&&(0,L.default)(t["".concat(n.__graphObjType,"Label")])(n.__data)||""}).hoverDuringDrag(!1).onHover(function(e){var n=e$(e);if(n!==t.hoverObj){var r=t.hoverObj?t.hoverObj.__graphObjType:null,o=t.hoverObj?t.hoverObj.__data:null,a=n?n.__graphObjType:null,d=n?n.__data:null;if(r&&r!==a){var u=t["on".concat("node"===r?"Node":"Link","Hover")];u&&u(null,o)}if(a){var l=t["on".concat("node"===a?"Node":"Link","Hover")];l&&l(d,r===a?o:null)}i.domElement.classList[(n&&t["on".concat("node"===a?"Node":"Link","Click")]||!n&&t.onBackgroundClick)&&(0,L.default)(t.showPointerCursor)(d)?"add":"remove"]("clickable"),t.hoverObj=n}}).clickAfterDrag(!1).onClick(function(e,n){var r=e$(e);if(r){var o=t["on".concat("node"===r.__graphObjType?"Node":"Link","Click")];o&&o(r.__data,n)}else t.onBackgroundClick&&t.onBackgroundClick(n)}).onRightClick(function(e,n){var r=e$(e);if(r){var o=t["on".concat("node"===r.__graphObjType?"Node":"Link","RightClick")];o&&o(r.__data,n)}else t.onBackgroundRightClick&&t.onBackgroundRightClick(n)}),this._animationCycle()}});function e$(e){for(var t=e;t&&!t.hasOwnProperty("__graphObjType");)t=t.parent;return t}var eN=e.i(45009);let eF={width:eN.default.number,height:eN.default.number,graphData:eN.default.shape({nodes:eN.default.arrayOf(eN.default.object).isRequired,links:eN.default.arrayOf(eN.default.object).isRequired}),backgroundColor:eN.default.string,nodeRelSize:eN.default.number,nodeId:eN.default.string,nodeLabel:eN.default.oneOfType([eN.default.string,eN.default.func]),nodeVal:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),nodeVisibility:eN.default.oneOfType([eN.default.bool,eN.default.string,eN.default.func]),nodeColor:eN.default.oneOfType([eN.default.string,eN.default.func]),nodeAutoColorBy:eN.default.oneOfType([eN.default.string,eN.default.func]),onNodeHover:eN.default.func,onNodeClick:eN.default.func,linkSource:eN.default.string,linkTarget:eN.default.string,linkLabel:eN.default.oneOfType([eN.default.string,eN.default.func]),linkVisibility:eN.default.oneOfType([eN.default.bool,eN.default.string,eN.default.func]),linkColor:eN.default.oneOfType([eN.default.string,eN.default.func]),linkAutoColorBy:eN.default.oneOfType([eN.default.string,eN.default.func]),linkWidth:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkCurvature:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkDirectionalArrowLength:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkDirectionalArrowColor:eN.default.oneOfType([eN.default.string,eN.default.func]),linkDirectionalArrowRelPos:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkDirectionalParticles:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkDirectionalParticleSpeed:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkDirectionalParticleOffset:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkDirectionalParticleWidth:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkDirectionalParticleColor:eN.default.oneOfType([eN.default.string,eN.default.func]),onLinkHover:eN.default.func,onLinkClick:eN.default.func,dagMode:eN.default.oneOf(["td","bu","lr","rl","zin","zout","radialin","radialout"]),dagLevelDistance:eN.default.number,dagNodeFilter:eN.default.func,onDagError:eN.default.func,d3AlphaMin:eN.default.number,d3AlphaDecay:eN.default.number,d3VelocityDecay:eN.default.number,warmupTicks:eN.default.number,cooldownTicks:eN.default.number,cooldownTime:eN.default.number,onEngineTick:eN.default.func,onEngineStop:eN.default.func,getGraphBbox:eN.default.func},ez={zoomToFit:eN.default.func,onNodeRightClick:eN.default.func,onNodeDrag:eN.default.func,onNodeDragEnd:eN.default.func,onLinkRightClick:eN.default.func,linkHoverPrecision:eN.default.number,onBackgroundClick:eN.default.func,onBackgroundRightClick:eN.default.func,showPointerCursor:eN.default.oneOfType([eN.default.bool,eN.default.func]),enablePointerInteraction:eN.default.bool,enableNodeDrag:eN.default.bool},eU={showNavInfo:eN.default.bool,nodeOpacity:eN.default.number,nodeResolution:eN.default.number,nodeThreeObject:eN.default.oneOfType([eN.default.object,eN.default.string,eN.default.func]),nodeThreeObjectExtend:eN.default.oneOfType([eN.default.bool,eN.default.string,eN.default.func]),nodePositionUpdate:eN.default.func,linkOpacity:eN.default.number,linkResolution:eN.default.number,linkCurveRotation:eN.default.oneOfType([eN.default.number,eN.default.string,eN.default.func]),linkMaterial:eN.default.oneOfType([eN.default.object,eN.default.string,eN.default.func]),linkThreeObject:eN.default.oneOfType([eN.default.object,eN.default.string,eN.default.func]),linkThreeObjectExtend:eN.default.oneOfType([eN.default.bool,eN.default.string,eN.default.func]),linkPositionUpdate:eN.default.func,linkDirectionalArrowResolution:eN.default.number,linkDirectionalParticleResolution:eN.default.number,linkDirectionalParticleThreeObject:eN.default.oneOfType([eN.default.object,eN.default.string,eN.default.func]),forceEngine:eN.default.oneOf(["d3","ngraph"]),ngraphPhysics:eN.default.object,numDimensions:eN.default.oneOf([1,2,3])};Object.assign({},eF,ez,{linkLineDash:eN.default.oneOfType([eN.default.arrayOf(eN.default.number),eN.default.string,eN.default.func]),nodeCanvasObjectMode:eN.default.oneOfType([eN.default.string,eN.default.func]),nodeCanvasObject:eN.default.func,nodePointerAreaPaint:eN.default.func,linkCanvasObjectMode:eN.default.oneOfType([eN.default.string,eN.default.func]),linkCanvasObject:eN.default.func,linkPointerAreaPaint:eN.default.func,linkDirectionalParticleCanvasObject:eN.default.func,autoPauseRedraw:eN.default.bool,minZoom:eN.default.number,maxZoom:eN.default.number,enableZoomInteraction:eN.default.oneOfType([eN.default.bool,eN.default.func]),enablePanInteraction:eN.default.oneOfType([eN.default.bool,eN.default.func]),onZoom:eN.default.func,onZoomEnd:eN.default.func,onRenderFramePre:eN.default.func,onRenderFramePost:eN.default.func});let eq=Object.assign({},eF,ez,eU,{enableNavigationControls:eN.default.bool,controlType:eN.default.oneOf(["trackball","orbit","fly"]),rendererConfig:eN.default.object,extraRenderers:eN.default.arrayOf(eN.default.shape({render:eN.default.func.isRequired}))});Object.assign({},eF,eU,{nodeDesc:eN.default.oneOfType([eN.default.string,eN.default.func]),linkDesc:eN.default.oneOfType([eN.default.string,eN.default.func])}),Object.assign({},eF,eU,{markerAttrs:eN.default.object,yOffset:eN.default.number,glScale:eN.default.number});let eG=(0,t.default)(eR,{methodNames:["emitParticle","d3Force","d3ReheatSimulation","stopAnimation","pauseAnimation","resumeAnimation","cameraPosition","zoomToFit","getGraphBbox","screen2GraphCoords","graph2ScreenCoords","postProcessingComposer","lights","scene","camera","renderer","controls","refresh"],initPropNames:["controlType","rendererConfig","extraRenderers"]});eG.displayName="ForceGraph3D",eG.propTypes=eq,e.s(["default",0,eG],83990)},10602,e=>{e.n(e.i(83990))}]);