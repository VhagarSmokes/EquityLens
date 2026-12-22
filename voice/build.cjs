const esbuild=require('esbuild'),fs=require('node:fs')
esbuild.buildSync({entryPoints:['voice.js'],bundle:true,format:'iife',platform:'browser',target:'es2020',minify:true,legalComments:'inline',loader:{'.html':'text','.css':'text'},define:{'process.env.NODE_ENV':'"production"'},outfile:process.argv[2]||'voice.bundle.js'})
