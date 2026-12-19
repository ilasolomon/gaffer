##########################################################################
#
#  Copyright (c) 2026, Gaffer[X] contributors. All rights reserved.
#
#  Redistribution and use in source and binary forms, with or without
#  modification, are permitted provided that the following conditions are
#  met:
#
#      * Redistributions of source code must retain the above
#        copyright notice, this list of conditions and the following
#        disclaimer.
#
#      * Redistributions in binary form must reproduce the above
#        copyright notice, this list of conditions and the following
#        disclaimer in the documentation and/or other materials provided with
#        the distribution.
#
#      * Neither the name of John Haddon nor the names of
#        any other contributors to this software may be used to endorse or
#        promote products derived from this software without specific prior
#        written permission.
#
#  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
#  IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
#  THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
#  PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR
#  CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
#  EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
#  PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
#  PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
#  LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
#  NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
#  SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
##########################################################################


import os
import pathlib
import sys
import unittest

import Gaffer
import GafferUI

from Qt import QtWidgets
import GafferUITest

class PathChooserWidgetTest( GafferUITest.TestCase ) :

	def testHistory( self ) :

		root = self.temporaryDirectory()
		( root / "a" / "b" ).mkdir( parents = True )
		( root / "c" ).mkdir()

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( root ) )
		dirPath = widget.directoryPathWidget().getPath()
		back = widget._PathChooserWidget__backButton
		forward = widget._PathChooserWidget__forwardButton

		self.assertFalse( back.getEnabled() )
		self.assertFalse( forward.getEnabled() )

		dirPath.setFromString( ( root / "a" ).as_posix() )
		dirPath.setFromString( ( root / "a" / "b" ).as_posix() )
		self.assertTrue( back.getEnabled() )

		back.clickedSignal()( back )
		self.assertEqual( str( dirPath ), ( root / "a" ).as_posix() )
		self.assertTrue( forward.getEnabled() )

		back.clickedSignal()( back )
		self.assertEqual( str( dirPath ), root.as_posix() )
		self.assertFalse( back.getEnabled() )

		forward.clickedSignal()( forward )
		self.assertEqual( str( dirPath ), ( root / "a" ).as_posix() )

		# Going somewhere new forgets the forward history.
		dirPath.setFromString( ( root / "c" ).as_posix() )
		self.assertFalse( forward.getEnabled() )

		back.clickedSignal()( back )
		self.assertEqual( str( dirPath ), ( root / "a" ).as_posix() )

	def testPlacesOnlyForFileSystemPaths( self ) :

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( self.temporaryDirectory() ) )
		self.assertTrue( widget._PathChooserWidget__placesWidget.getVisible() )

		widget = GafferUI.PathChooserWidget( Gaffer.DictPath( { "a" : 1 }, "/" ) )
		self.assertFalse( widget._PathChooserWidget__placesWidget.getVisible() )

	def testBookmarksDontRepeatLocations( self ) :

		root = self.temporaryDirectory()
		( root / "shots" ).mkdir()

		application = Gaffer.ApplicationRoot( "testApp" )
		bookmarks = GafferUI.Bookmarks.acquire( application )
		bookmarks.add( "Shots", ( root / "shots" ).as_posix() )
		bookmarks.add( "Home", pathlib.Path.home().as_posix() )
		bookmarks.add( "Missing", ( root / "missing" ).as_posix() )
		drive = os.environ.get( "SystemDrive", "C:" ) if os.name == "nt" else None
		if drive :
			bookmarks.add( "Drives/" + drive, drive + "/" )

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( root ), bookmarks = bookmarks )

		tree = widget._PathChooserWidget__placesWidget._qtWidget()
		sections = {}
		for i in range( tree.topLevelItemCount() ) :
			section = tree.topLevelItem( i )
			sections[section.text( 0 )] = [ section.child( j ).text( 0 ) for j in range( section.childCount() ) ]

		self.assertEqual( sections["Bookmarks"], [ "Shots" ] )
		self.assertIn( "Home", sections["Locations"] )
		if drive :
			self.assertTrue( any( l.startswith( drive ) for l in sections["Locations"] ) )

	def testPlaceChosen( self ) :

		root = self.temporaryDirectory()
		( root / "a" ).mkdir()

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( root ) )
		widget._PathChooserWidget__placeChosen( ( root / "a" ).as_posix() )
		self.assertEqual( str( widget.directoryPathWidget().getPath() ), ( root / "a" ).as_posix() )
		self.assertEqual( str( widget.getPath() ), ( root / "a" ).as_posix() )

	@unittest.skipIf( os.name != "nt", "Drives exist only on Windows." )
	def testWindowsDrives( self ) :

		module = sys.modules["GafferUI.PathChooserWidget"]
		drives = [ d[0] for d in module._windowsDrives() ]
		self.assertIn( os.environ["SystemDrive"].upper(), drives )

	@unittest.skipIf( os.name != "nt", "Drives exist only on Windows." )
	def testBreadCrumbsShowDrive( self ) :

		path = Gaffer.FileSystemPath( self.temporaryDirectory() )
		crumbs = GafferUI.BreadCrumbsWidget( path )
		rootButton = crumbs._BreadCrumbsWidget__pathButtonContainer[0]
		self.assertEqual( rootButton.getText(), path.root().rstrip( "/" ) )

	def testFileDetails( self ) :

		fileName = self.temporaryDirectory() / "look.mtlx"
		fileName.write_text(
			'<?xml version="1.0"?>\n<materialx version="1.39">\n'
			'  <surfacematerial name="mat1" type="material" />\n'
			'  <surfacematerial name="mat2" type="material" />\n'
			'</materialx>\n'
		)

		preview = GafferUI.FileDetailsPathPreview( Gaffer.FileSystemPath( fileName ) )
		self.assertTrue( preview.isValid() )
		details = dict( preview._load() )
		self.assertEqual( details["Name"], "look.mtlx" )
		self.assertEqual( details["Type"], "MaterialX document" )
		self.assertEqual( details["MaterialX"], "1.39" )
		self.assertEqual( details["Materials"], "mat1, mat2" )

		self.assertFalse( GafferUI.FileDetailsPathPreview( Gaffer.FileSystemPath( fileName.parent ) ).isValid() )

	def __listedNames( self, widget ) :

		listingPath = widget.pathListingWidget().getPath()
		return sorted( c[-1] for c in listingPath.children() )

	def testUDIMGrouping( self ) :

		directory = self.temporaryDirectory()
		for tile in ( 1001, 1002, 1011 ) :
			( directory / "albedo.{}.png".format( tile ) ).write_bytes( b"x" )
		( directory / "metal_1021.exr" ).write_bytes( b"x" )
		( directory / "notes.txt" ).write_bytes( b"x" )
		( directory / "v1001" ).mkdir()

		for includeSequences in ( False, True ) :

			with self.subTest( includeSequences = includeSequences ) :

				path = Gaffer.FileSystemPath( directory, includeSequences = includeSequences )
				path.setFilter( Gaffer.FileSystemPath.createStandardFilter( includeSequenceFilter = includeSequences ) )
				widget = GafferUI.PathChooserWidget( path )
				switch = widget._PathChooserWidget__udimSwitch

				switch.setState( True )
				self.assertEqual( self.__listedNames( widget ), [ "albedo.<UDIM>.png", "metal_<UDIM>.exr", "notes.txt", "v1001" ] )

				udimPath = [ c for c in widget.pathListingWidget().getPath().children() if c[-1] == "albedo.<UDIM>.png" ][0]
				self.assertTrue( udimPath.isValid() )
				self.assertTrue( udimPath.isLeaf() )

				switch.setState( False )
				self.assertNotIn( "albedo.<UDIM>.png", self.__listedNames( widget ) )

		# The choice is remembered for the next chooser.
		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( directory ) )
		self.assertFalse( widget._PathChooserWidget__udimSwitch.getState() )
		widget._PathChooserWidget__udimSwitch.setState( True )

	def testFileTypeButtons( self ) :

		directory = self.temporaryDirectory()
		for name in ( "a.exr", "b.usda", "c.mtlx", "d.gfr", "e.txt", "F.PNG" ) :
			( directory / name ).write_bytes( b"x" )
		( directory / "folder" ).mkdir()

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( directory ) )
		self.assertEqual( len( self.__listedNames( widget ) ), 7 )

		for label, expected in [
			( "Images", [ "F.PNG", "a.exr", "folder" ] ),
			( "Scenes", [ "b.usda", "folder" ] ),
			( "MaterialX", [ "c.mtlx", "folder" ] ),
			( "Gaffer", [ "d.gfr", "folder" ] ),
			( "All", [ "F.PNG", "a.exr", "b.usda", "c.mtlx", "d.gfr", "e.txt", "folder" ] ),
		] :
			with self.subTest( label = label ) :
				button = dict( widget._PathChooserWidget__fileTypeButtons )[label]
				button.clickedSignal()( button )
				self.assertEqual( self.__listedNames( widget ), expected )
				self.assertTrue( button._qtWidget().isChecked() )

	def __fileTypeLabels( self, widget ) :

		return [ label for label, button in widget._PathChooserWidget__fileTypeButtons ]

	def __checkedFileType( self, widget ) :

		return [ label for label, button in widget._PathChooserWidget__fileTypeButtons if button._qtWidget().isChecked() ]

	def __filterCheckBoxes( self, widget ) :

		filterUI = widget._PathChooserWidget__filterFrame.getChild()
		if filterUI is None :
			return []
		return [ c.text() for c in filterUI._qtWidget().findChildren( QtWidgets.QCheckBox ) ]

	def testCallerExtensionsBecomeFileType( self ) :

		directory = self.temporaryDirectory()
		for name in ( "a.gfr", "b.exr", "c.png", "d.usda", "e.mtlx", "f.txt" ) :
			( directory / name ).write_bytes( b"x" )
		( directory / "folder" ).mkdir()

		# One type of file : its button replaces the "Show only" check box.
		path = Gaffer.FileSystemPath( directory )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter( [ "gfr" ] ) )
		widget = GafferUI.PathChooserWidget( path )

		self.assertEqual( self.__fileTypeLabels( widget ), [ "All", ".gfr" ] )
		self.assertEqual( self.__checkedFileType( widget ), [ ".gfr" ] )
		self.assertEqual( self.__listedNames( widget ), [ "a.gfr", "folder" ] )
		self.assertNotIn( "Show only .gfr files", self.__filterCheckBoxes( widget ) )
		self.assertIn( "Show hidden files", self.__filterCheckBoxes( widget ) )

		button = dict( widget._PathChooserWidget__fileTypeButtons )["All"]
		button.clickedSignal()( button )
		self.assertEqual( len( self.__listedNames( widget ) ), 7 )

		# UDIMs are only for images.
		self.assertFalse( widget._PathChooserWidget__udimSwitch.getVisible() )

		# Several types : the groups that have some of them get buttons too,
		# for just the extensions the caller asked for.
		path = Gaffer.FileSystemPath( directory )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter( [ "exr", "usda", "mtlx", "tif" ] ) )
		widget = GafferUI.PathChooserWidget( path )

		self.assertEqual( self.__fileTypeLabels( widget ), [ "All", "Supported", "Images", "Scenes", "MaterialX" ] )
		self.assertTrue( widget._PathChooserWidget__udimSwitch.getVisible() )
		self.assertEqual( self.__checkedFileType( widget ), [ "Supported" ] )
		self.assertEqual( self.__listedNames( widget ), [ "b.exr", "d.usda", "e.mtlx", "folder" ] )

		button = dict( widget._PathChooserWidget__fileTypeButtons )["Images"]
		button.clickedSignal()( button )
		self.assertEqual( self.__listedNames( widget ), [ "b.exr", "folder" ] )

		# A caller's filter that starts disabled leaves "All" chosen.
		path = Gaffer.FileSystemPath( directory )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter( [ "gfr" ] ) )
		path.getFilter().getFilters()[0].setEnabled( False )
		widget = GafferUI.PathChooserWidget( path )
		self.assertEqual( self.__checkedFileType( widget ), [ "All" ] )

	def testGroupSequences( self ) :

		directory = self.temporaryDirectory()
		for frame in ( 1, 2, 3 ) :
			( directory / "a.{}.exr".format( frame ) ).write_bytes( b"x" )
		( directory / "b.exr" ).write_bytes( b"x" )

		path = Gaffer.FileSystemPath( directory, includeSequences = True )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter( includeSequenceFilter = True ) )
		widget = GafferUI.PathChooserWidget( path )
		switch = widget._PathChooserWidget__sequenceSwitch

		self.assertTrue( switch.getVisible() )
		self.assertNotIn( "Show sequences", self.__filterCheckBoxes( widget ) )

		switch.setState( True )
		self.assertEqual( self.__listedNames( widget ), [ "a.#.exr", "b.exr" ] )

		switch.setState( False )
		self.assertEqual( self.__listedNames( widget ), [ "a.1.exr", "a.2.exr", "a.3.exr", "b.exr" ] )

		# The choice is remembered for the next chooser.
		widget = GafferUI.PathChooserWidget( path.copy() )
		self.assertFalse( widget._PathChooserWidget__sequenceSwitch.getState() )
		widget._PathChooserWidget__sequenceSwitch.setState( True )

		# Paths that can't hold sequences have no switch, and list every file.
		path = Gaffer.FileSystemPath( directory )
		path.setFilter( Gaffer.FileSystemPath.createStandardFilter() )
		widget = GafferUI.PathChooserWidget( path )
		self.assertFalse( widget._PathChooserWidget__sequenceSwitch.getVisible() )
		self.assertEqual( self.__listedNames( widget ), [ "a.1.exr", "a.2.exr", "a.3.exr", "b.exr" ] )

	def testFileTypeRowOnlyForFileSystemPaths( self ) :

		widget = GafferUI.PathChooserWidget( Gaffer.DictPath( { "a" : 1 }, "/" ) )
		self.assertFalse( widget._PathChooserWidget__fileTypeRow.getVisible() )
		self.assertEqual( self.__listedNames( widget ), [ "a" ] )

	def testFolderIcons( self ) :

		directory = self.temporaryDirectory()
		( directory / "folder" ).mkdir()
		( directory / "file.exr" ).write_bytes( b"x" )

		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( directory ) )
		column = widget.pathListingWidget().getColumns()[0]
		self.assertIs( column, GafferUI.PathListingWidget.defaultFileSystemNameColumn )
		self.assertEqual( column.headerData( widget.pathListingWidget().getPath() ).value, "Name" )

		children = { c[-1] : c for c in widget.pathListingWidget().getPath().children() }
		folder = column.cellData( children["folder"] )
		self.assertEqual( folder.value, "folder" )
		self.assertEqual( folder.icon, "pathChooserFolder.png" )
		self.assertIsNotNone( GafferUI.Image._qtPixmapFromFile( "pathChooserFolder.png" ) )

		file = column.cellData( children["file.exr"] )
		self.assertEqual( file.value, "file.exr" )
		self.assertIsNone( file.icon )

		# Only file system paths get folder icons.
		self.assertIsNone( column.cellData( Gaffer.DictPath( { "a" : { "b" : 1 } }, "/a" ) ).icon )

	def testListingSplitContainer( self ) :

		# Clients such as the BrowserEditor resize the listing and preview by
		# finding the SplitContainer that holds them both, and nothing else.
		widget = GafferUI.PathChooserWidget( Gaffer.FileSystemPath( self.temporaryDirectory() ), previewTypes = [ "Details" ] )
		splitContainer = widget.pathListingWidget().ancestor( GafferUI.SplitContainer )
		self.assertEqual( len( splitContainer ), 2 )
		self.assertIs( splitContainer[0], widget.pathListingWidget() )

	def testDialogueHasPreviews( self ) :

		dialogue = GafferUI.PathChooserDialogue( Gaffer.FileSystemPath( self.temporaryDirectory() ) )
		self.assertIsNotNone( dialogue.pathChooserWidget()._PathChooserWidget__previewWidget )

		dialogue = GafferUI.PathChooserDialogue( Gaffer.DictPath( { "a" : 1 }, "/" ) )
		self.assertIsNone( dialogue.pathChooserWidget()._PathChooserWidget__previewWidget )

if __name__ == "__main__":
	unittest.main()
